    // Predict only a repeated choice in the next layer. The kernel may
    // ignore the hint. Never modify weights, cache maps or router IDs.
    bool levi_hint = std::getenv("LEVIATHAN_HINT") != nullptr;
    std::vector<std::vector<int32_t>> levi_last;
    std::vector<int32_t> levi_repeat;
    void levi_forecast(int32_t il, int64_t n_tokens) {
#if defined(__linux__)
        if (!levi_hint || reader || n_tokens!=1 || layers.empty()) return;
        if (levi_last.empty()) {
            levi_last.resize(layers.size());
            levi_repeat.assign(layers.size(),-1);
        }
        auto & past=levi_last[il];
        levi_repeat[il]=-1;
        for (int32_t id : ids) {
            if (std::find(past.begin(),past.end(),id)!=past.end()) {
                levi_repeat[il]=id;
                break;
            }
        }
        past=ids;
        const size_t next=(size_t(il)+1)%layers.size();
        auto & target=layers[next];
        const int32_t id=levi_repeat[next];
        if (id<0 || target.ig<0 || !groups[target.ig].host || !target.slot_map ||
            !target.slot_map->data || target.experts.empty()) return;
        const auto & group_ref=groups[target.ig];
        const auto * map=static_cast<const int32_t *>(target.slot_map->data);
        if (id>=target.experts.front()->ne[2] || map[id]<group_ref.n_slots) return;
        const auto * w=target.experts.front();
        if (!w->data || !w->nb[2]) return;
        const long page=sysconf(_SC_PAGESIZE);
        if (page<=0) return;
        const uintptr_t start=reinterpret_cast<uintptr_t>(w->data)+size_t(id)*w->nb[2];
        const uintptr_t aligned=start-start%size_t(page);
        madvise(reinterpret_cast<void *>(aligned),std::min<size_t>(w->nb[2],262144)+start-aligned,MADV_WILLNEED);
#else
        (void)il; (void)n_tokens;
#endif
    }
