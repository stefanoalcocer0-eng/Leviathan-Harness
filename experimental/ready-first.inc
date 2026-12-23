    // Only for one wave of disjoint decoder bank writes. A worker never
    // calls the GPU backend. Each slot is dispatched once and fenced once.
    bool forge_ready_first = std::getenv("FORGE_READY_FIRST") != nullptr;
    uint64_t forge_waves = 0, forge_advanced = 0;

    bool forge_wave(ggml_backend_t backend, stage & st) {
        const size_t count = pieces.size();
        if (!forge_ready_first || count < 2 || count > st.slots.size() || count > 64) {
            return false;
        }
        for (size_t i = 0; i < count; ++i) {
            const piece & a = pieces[i];
            for (size_t j = 0; j < i; ++j) {
                const piece & b = pieces[j];
                if (a.dst == b.dst && a.dst_offs < b.dst_offs + b.n &&
                    b.dst_offs < a.dst_offs + a.n) return false;
            }
        }
        ++forge_waves;
        for (size_t i = 0; i < count; ++i) {
            slot & s = st.slots[(st.next+i) % st.slots.size()];
            if (s.busy) {
                if (s.event) ggml_backend_event_synchronize(s.event);
                else ggml_backend_synchronize(backend);
                s.busy = false;
            }
            pieces[i].buf = s.data;
            {
                std::lock_guard<std::mutex> guard(mutex);
                n_ready = i+1;
            }
            cv_work.notify_one();
        }
        uint64_t consumed = 0;
        for (size_t done = 0; done < count; ++done) {
            size_t chosen = count;
            bool success = false;
            {
                std::unique_lock<std::mutex> guard(mutex);
                cv_done.wait(guard, [&]() {
                    for (size_t i=0; i<count; ++i) {
                        if (!(consumed & (uint64_t(1)<<i)) && state[i]) {
                            chosen = i;
                            return true;
                        }
                    }
                    return false;
                });
                success = state[chosen] == 1;
            }
            const uint64_t bit = uint64_t(1)<<chosen;
            if ((consumed & (bit-1)) != bit-1) ++forge_advanced;
            consumed |= bit;
            const piece & p = pieces[chosen];
            if (!success) {
                if (ok) LLAMA_LOG_WARN("Forge read error, falling back to mmap\n");
                ok = false;
                ggml_backend_tensor_set_async(backend,p.dst,p.src,p.dst_offs,p.n);
                continue;
            }
            ggml_backend_tensor_set_async(backend,p.dst,p.buf+p.skew,p.dst_offs,p.n);
            slot & s = st.slots[(st.next+chosen)%st.slots.size()];
            if (s.event) ggml_backend_event_record(s.event,backend);
            s.busy = true;
            bytes += p.n;
        }
        st.next = (st.next+count)%st.slots.size();
        return true;
    }
