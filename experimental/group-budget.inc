            // Cover rare layouts before dividing the residual in proportion
            // to bytes. Stay inside the per-device budget incl. slot padding.
            if (std::getenv("FORGE_GROUP_FLOOR") != nullptr) {
                const size_t cap = (size_t) ((double) size*d.split/split_sum);
                size_t floor_sum = 0;
                bool starved = false;
                for (const auto & peer : groups) {
                    if (peer.id != g.id) continue;
                    const size_t need = alloc_size(peer, n_expert_used);
                    floor_sum += need;
                    if ((size_t)((double)cap*peer.host_bytes/d.host_bytes) < need) starved = true;
                }
                if (starved && floor_sum <= cap) {
                    budget = alloc_size(g, n_expert_used)
                           + (size_t)((double)(cap-floor_sum)*g.host_bytes/d.host_bytes);
                    LLAMA_LOG_INFO("Forge group floor: %zu layers, %zu bytes assigned\n", g.layers.size(), budget);
                }
            }
            // A trace plan is all-or-nothing. Revalidate every group before
            // changing even the first one. Never grow the device budget.
            if (const char * raw = std::getenv("FORGE_GROUP_PLAN")) {
                std::istringstream stream(raw);
                const size_t cap = (size_t)((double)size*d.split/split_sum);
                size_t left = cap, proposed = 0;
                bool valid = true;
                for (const auto & peer : groups) {
                    size_t first = 0, count = 0, host = 0, bytes = 0;
                    if (!(stream >> first >> count >> host >> bytes) ||
                        peer.id != g.id || peer.layers.empty() ||
                        (size_t)peer.layers.front() != first ||
                        peer.layers.size() != count || peer.host_bytes != host ||
                        bytes > left || bytes < alloc_size(peer, n_expert_used)) {
                        valid = false;
                        break;
                    }
                    left -= bytes;
                    if (&peer == &g) proposed = bytes;
                }
                std::string extra;
                if (valid && proposed && !(stream >> extra)) {
                    budget = proposed;
                    LLAMA_LOG_INFO("Forge trace plan: first layer %d, %zu bytes\n",
                                   (int)g.layers.front(), budget);
                } else {
                    LLAMA_LOG_WARN("Forge trace plan mismatch; keeping default allocation\n");
                }
            }
