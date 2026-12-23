    // Per-layer empirical reuse forecast, evaluated only at host replacement.
    // No expert is skipped or prefetched. Baseline remains active in prefill.
    bool forge_renewal = std::getenv("FORGE_RENEWAL") != nullptr;
    std::vector<float> forge_short;
    std::vector<int64_t> forge_seen;
    uint64_t forge_calls = 0;

    void forge_observe(int32_t il, int32_t key, int64_t batch) {
        if (!forge_renewal) return;
        if (forge_short.size()!=crf.size()) {
            forge_short.assign(crf.size(),0.0f);
            forge_seen.assign(crf.size(),-1);
        }
        const int64_t t = clock[il];
        if (batch == 1) {
            const int64_t gap = forge_seen[key] < 0 ? 128 : std::max<int64_t>(0,t-forge_seen[key]);
            forge_short[key] = 1.0f + forge_short[key]*std::exp2(-float(gap)/4.0f);
            forge_seen[key] = t;
        }
    }

    int32_t forge_victim(int32_t il, int64_t batch) {
        if (!forge_renewal || batch!=1 || n_filled<n_slots || forge_short.empty()) {
            return victim(il);
        }
        if (++forge_calls==1) LLAMA_LOG_INFO("Forge renewal enabled for %d cache slots\n", n_slots);
        int32_t best=-1;
        double lowest=1e100;
        // Inspect both the oldest and a few newer entries of each class.
        // A burst in a rare expert should survive the next layer sweep.
        for (int c=0; c<n_class; ++c) {
            int checked=0;
            for (int32_t s=head[c]; s>=0 && checked<4; s=next[s]) {
                const int32_t key=key_of[s];
                if (key<0) return s;
                if (is_selected(il,key)) continue;
                ++checked;
                const int32_t layer=key_layer(key);
                const int64_t age=std::max<int64_t>(0,clock[layer]-last_use[key]);
                const int64_t recent=forge_seen[key]<0 ? 256 : clock[layer]-forge_seen[key];
                const double short_rate=forge_short[key]*std::exp2(-double(std::max<int64_t>(0,recent))/4.0)/6.285;
                const double long_rate=crf[key]*decay(age)/185.17;
                // Next pass visits higher-numbered layers before wrapping.
                const int distance=(layer-il+(int)clock.size())%(int)clock.size();
                const double delay=distance ? double(distance)/clock.size() : 1.0;
                const double value=(0.65*short_rate+0.35*long_rate)/(1.0+0.2*delay);
                if (value<lowest) { lowest=value; best=s; }
            }
        }
        return best<0 ? victim(il) : best;
    }
