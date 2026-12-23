    // 32 frames per 8 MiB set. A cached piece may span disjoint frames.
    static constexpr size_t forge_frame = 256*1024;
    static constexpr size_t forge_frames = 32;
    static constexpr size_t forge_max_parts = (slot_size+forge_frame-1)/forge_frame;
    struct forge_line {
        const uint8_t * src = nullptr;
        size_t length = 0;
        uint64_t last = 0;
        unsigned heat = 0;
        size_t frame[forge_max_parts] = {};
    };
    struct forge_set {
        std::mutex lock;
        forge_line lines[forge_frames];
        std::unique_ptr<uint8_t[]> pool;
        uint32_t occupied = 0;
        size_t free_count = forge_frames;
        uint64_t history[128] = {};
        uint64_t clock = 0, hits = 0, reads = 0, saved = 0, evictions = 0;
    };
    bool levi_phase = std::getenv("LEVIATHAN_PHASE") != nullptr;
    bool levi_decode = false;
    size_t levi_limit = 0;
    size_t levi_tick = 0;
    // Called by the sole producer between uploads, after outstanding
    // workers have finished staging copies into separate pinned buffers.
    void levi_balance(bool decode) {
        levi_decode=decode;
        if (!levi_phase || !forge_count || (++levi_tick % 256)!=1) return;
        const size_t available=llama_moe_cache_mem_available();
        if (!available) return;
        const size_t mib=1024*1024;
        const char * value=std::getenv("LEVIATHAN_RESERVE_MIB");
        const size_t reserve=value ? size_t(std::strtoul(value,nullptr,10))*mib : 3072*mib;
        if (available<reserve && levi_limit>0) {
            size_t reduce=std::min(levi_limit,1+(reserve-available)/(8*mib));
            while (reduce--) {
                auto & set=forge_sets[--levi_limit];
                std::lock_guard<std::mutex> guard(set.lock);
                set.pool.reset();
                set.occupied=0;
                set.free_count=forge_frames;
                for (auto & line:set.lines) line.src=nullptr;
            }
        } else if (decode && available>reserve+512*mib && levi_limit<forge_count) {
            levi_limit=std::min(forge_count,levi_limit+4);
        }
    }
    size_t forge_count = 0;
    std::unique_ptr<forge_set[]> forge_sets;

    void forge_init() {
        const char * raw = std::getenv("FORGE_RAM_MIB");
        if (!raw) return;
        const long mib = std::min<long>(4096, std::strtol(raw, nullptr, 10));
        if (mib < 8) return;
        const size_t request = std::min<size_t>(size_t(mib)*1024*1024, llama_moe_cache_mem_available()/4);
        forge_count = request/(forge_frame*forge_frames);
        if (!forge_count) return;
        forge_sets.reset(new (std::nothrow) forge_set[forge_count]);
        if (!forge_sets) forge_count = 0;
        levi_limit=forge_count;
        LLAMA_LOG_INFO("Forge packed RAM: %zu sets, %zu MiB ceiling\n",forge_count,forge_count*8);
    }

    static size_t forge_parts(size_t length) {
        return (length+forge_frame-1)/forge_frame;
    }

    bool forge_read(const piece & p) {
        if (!forge_count || !p.buf || !p.src || !p.n || p.n>slot_size) return read_piece(p);
        uint64_t h = uint64_t(reinterpret_cast<uintptr_t>(p.src)) ^ (uint64_t(p.n)<<23);
        h ^= h>>30; h *= UINT64_C(0xbf58476d1ce4e5b9);
        h ^= h>>27; h *= UINT64_C(0x94d049bb133111eb);
        h ^= h>>31;
        if (h%forge_count>=levi_limit) return read_piece(p);
        auto & set=forge_sets[h%forge_count];
        bool admit;
        {
            std::lock_guard<std::mutex> guard(set.lock);
            ++set.clock;
            for (auto & line : set.lines) {
                if (line.src==p.src && line.length==p.n) {
                    for (size_t j=0; j<forge_parts(p.n); ++j) {
                        const size_t offset=j*forge_frame;
                        std::memcpy(p.buf+p.skew+offset,set.pool.get()+line.frame[j]*forge_frame,
                                    std::min<size_t>(forge_frame,p.n-offset));
                    }
                    // Release cold promoted copies for reuse by other lines.
                    if (levi_phase && levi_decode && line.heat==0 && set.free_count<4) {
                        for (size_t part=0;part<forge_parts(line.length);++part) {
                            set.occupied &= ~(uint32_t(1)<<line.frame[part]);
                            ++set.free_count;
                        }
                        line.src=nullptr;
                    }
                    line.heat=std::min(7u,line.heat+1);
                    line.last=set.clock;
                    ++set.hits;
                    set.saved+=p.n;
                    return true;
                }
            }
            uint64_t & tag=set.history[(h>>32)&127];
            admit=tag==(h|1) && (!levi_phase || levi_decode);
            if (!levi_phase || levi_decode) tag=h|1;
            ++set.reads;
        }
        // Keep the disk operation outside the set mutex. Failed reads never enter the cache.
        if (!read_piece(p)) return false;
        if (!admit) return true;
        std::lock_guard<std::mutex> guard(set.lock);
        for (const auto & line : set.lines) {
            if (line.src==p.src && line.length==p.n) return true;
        }
        if (!set.pool) set.pool.reset(new (std::nothrow) uint8_t[forge_frames*forge_frame]);
        if (!set.pool) return true;
        const size_t need=forge_parts(p.n);
        while (set.free_count<need) {
            forge_line * victim=nullptr;
            uint64_t best=0;
            for (auto & line : set.lines) {
                if (!line.src) continue;
                // Age eventually overcomes historical frequency. Penalize underfilled frames.
                const size_t cap=forge_parts(line.length)*forge_frame;
                const uint64_t score=(set.clock-line.last+1)*cap/((line.heat+1)*line.length);
                if (!victim || score>best) {best=score; victim=&line;}
            }
            if (!victim) return true;
            for (size_t j=0; j<forge_parts(victim->length); ++j) {
                set.occupied &= ~(uint32_t(1)<<victim->frame[j]);
                ++set.free_count;
            }
            victim->src=nullptr;
            ++set.evictions;
        }
        for (auto & line : set.lines) {
            if (line.src) continue;
            size_t j=0;
            for (size_t i=0; i<forge_frames && j<need; ++i) {
                const uint32_t bit=uint32_t(1)<<i;
                if (set.occupied&bit) continue;
                const size_t off=j*forge_frame;
                std::memcpy(set.pool.get()+i*forge_frame,p.buf+p.skew+off,
                            std::min<size_t>(forge_frame,p.n-off));
                line.frame[j++]=i;
                set.occupied|=bit;
                --set.free_count;
            }
            GGML_ASSERT(j==need);
            line.src=p.src;
            line.length=p.n;
            line.last=++set.clock;
            line.heat=0;
            break;
        }
        return true;
    }

    void forge_report() {
        if (forge_ready_first) LLAMA_LOG_INFO("Forge ready-first: waves=%llu advanced=%llu\n",
                (unsigned long long)forge_waves,(unsigned long long)forge_advanced);
        size_t hits=0, reads=0, saved=0, used=0, payload=0, evicted=0;
        for (size_t i=0; i<forge_count; ++i) {
            const auto & set=forge_sets[i];
            hits+=set.hits; reads+=set.reads; saved+=set.saved; evicted+=set.evictions;
            used+=(forge_frames-set.free_count)*forge_frame;
            for (const auto & line : set.lines) if (line.src) payload+=line.length;
        }
        if (forge_count) LLAMA_LOG_INFO("Forge packed RAM: hits=%zu reads=%zu saved=%zu evictions=%zu payload=%zu occupied=%zu bytes\n",
                                         hits,reads,saved,evicted,payload,used);
    }
