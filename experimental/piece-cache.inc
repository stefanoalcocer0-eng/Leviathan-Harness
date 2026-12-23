    // Forge: second-touch admission in front of direct I/O. A hit copies
    // into the original pinned staging slot, preserving its upload fence.
    // Lifetime is one reader, with immutable, simultaneously mapped GGUFs.
    struct forge_line {
        const uint8_t * src = nullptr;
        size_t length = 0;
        uint64_t last = 0;
        std::unique_ptr<uint8_t[]> bytes;
    };
    struct forge_set {
        std::mutex lock;
        forge_line ways[4];
        uint64_t ghost[64] = {};
        uint64_t clock = 0;
        uint64_t hits = 0, saved = 0, reads = 0;
    };
    size_t forge_count = 0;
    std::unique_ptr<forge_set[]> forge_sets;

    void forge_init() {
        const char * raw = std::getenv("FORGE_RAM_MIB");
        if (!raw) return;
        const long mib = std::min<long>(4096, std::strtol(raw, nullptr, 10));
        if (mib < 8) return;
        const size_t avail = llama_moe_cache_mem_available();
        const size_t request = std::min<size_t>(size_t(mib)*1024*1024, avail/4);
        forge_count = request / (4*slot_size);
        if (!forge_count) return;
        forge_sets.reset(new (std::nothrow) forge_set[forge_count]);
        if (!forge_sets) forge_count = 0;
        LLAMA_LOG_INFO("Forge RAM: %zu sets, at most %zu MiB\n", forge_count, forge_count*4*slot_size/1024/1024);
    }

    bool forge_read(const piece & p) {
        if (!forge_count || !p.buf || !p.src || p.n == 0 || p.n > slot_size) return read_piece(p);
        uint64_t h = uint64_t(reinterpret_cast<uintptr_t>(p.src)) ^ (uint64_t(p.n) << 23);
        h ^= h >> 30; h *= UINT64_C(0xbf58476d1ce4e5b9);
        h ^= h >> 27; h *= UINT64_C(0x94d049bb133111eb);
        h ^= h >> 31;
        auto & set = forge_sets[h % forge_count];
        bool admit;
        {
            std::lock_guard<std::mutex> guard(set.lock);
            ++set.clock;
            for (auto & line : set.ways) {
                if (line.src == p.src && line.length == p.n) {
                    std::memcpy(p.buf + p.skew, line.bytes.get(), p.n);
                    line.last = set.clock;
                    ++set.hits;
                    set.saved += p.n;
                    return true;
                }
            }
            ++set.reads;
            uint64_t & tag = set.ghost[(h >> 32) & 63];
            admit = tag == (h | 1);
            tag = h | 1;
        }
        if (!read_piece(p)) return false;
        if (!admit) return true;
        std::lock_guard<std::mutex> guard(set.lock);
        auto * victim = &set.ways[0];
        for (auto & line : set.ways) {
            if (line.src == p.src && line.length == p.n) return true;
            if (line.last < victim->last) victim = &line;
        }
        if (!victim->bytes) victim->bytes.reset(new (std::nothrow) uint8_t[slot_size]);
        if (!victim->bytes) return true;
        std::memcpy(victim->bytes.get(), p.buf + p.skew, p.n);
        victim->src = p.src;
        victim->length = p.n;
        victim->last = ++set.clock;
        return true;
    }

    void forge_report() {
        if (forge_ready_first) LLAMA_LOG_INFO("Forge ready-first: waves=%llu advanced=%llu\n",
            (unsigned long long)forge_waves,(unsigned long long)forge_advanced);
        size_t hits = 0, reads = 0, saved = 0;
        for (size_t i = 0; i < forge_count; ++i) {
            hits += forge_sets[i].hits;
            reads += forge_sets[i].reads;
            saved += forge_sets[i].saved;
        }
        if (forge_count) LLAMA_LOG_INFO("Forge RAM: hits=%zu read attempts=%zu avoided payload=%zu bytes\n", hits, reads, saved);
    }
