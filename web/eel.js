(function () {
    const exposed = {};
    const activePolls = new Map();

    function asJson(response) {
        if (!response.ok) {
            return response.text().then(text => {
                throw new Error(text || `HTTP ${response.status}`);
            });
        }
        return response.json();
    }

    function api(path, options = {}) {
        return fetch(path, {
            ...options,
            headers: {
                "Content-Type": "application/json",
                ...(options.headers || {}),
            },
        }).then(asJson);
    }

    function callExposed(name, ...args) {
        try {
            if (typeof exposed[name] === "function") exposed[name](...args);
        } catch (error) {
            console.error(`exposed ${name} failed`, error);
        }
    }

    function pollJob(jobId) {
        if (!jobId || activePolls.has(jobId)) return;
        let lastLogIndex = 0;
        let lastProgress = "";

        const tick = async () => {
            try {
                const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);

                const logs = Array.isArray(job.logs) ? job.logs : [];
                for (const entry of logs.slice(lastLogIndex)) {
                    callExposed("add_log", entry.message || "", entry.type || "info");
                }
                lastLogIndex = logs.length;

                if (job.progress && Number(job.progress.total) > 0) {
                    const progressKey = `${job.progress.current}/${job.progress.total}`;
                    if (progressKey !== lastProgress) {
                        lastProgress = progressKey;
                        callExposed("update_progress", job.progress.current, job.progress.total);
                    }
                }

                if (job.status === "done") {
                    clearInterval(activePolls.get(jobId));
                    activePolls.delete(jobId);
                    callExposed("display_results", Array.isArray(job.results) ? job.results : []);
                } else if (job.status === "error") {
                    clearInterval(activePolls.get(jobId));
                    activePolls.delete(jobId);
                    callExposed("add_log", job.error || "Fehler beim Scraping", "error");
                    callExposed("display_results", []);
                }
            } catch (error) {
                clearInterval(activePolls.get(jobId));
                activePolls.delete(jobId);
                callExposed("add_log", error.message || String(error), "error");
                callExposed("display_results", []);
            }
        };

        const timer = setInterval(tick, 900);
        activePolls.set(jobId, timer);
        tick();
    }

    window.eel = {
        expose(fn) {
            if (typeof fn === "function" && fn.name) exposed[fn.name] = fn;
            return fn;
        },

        get_blacklist() {
            return () => api("/api/blacklist");
        },
        add_to_blacklist(url) {
            return () => api("/api/blacklist", {
                method: "POST",
                body: JSON.stringify({ url }),
            });
        },
        remove_from_blacklist(url) {
            return () => api("/api/blacklist", {
                method: "DELETE",
                body: JSON.stringify({ url }),
            });
        },
        reset_blacklist() {
            return () => api("/api/blacklist/reset", { method: "POST" });
        },

        get_favorites() {
            return () => api("/api/favorites");
        },
        add_to_favorites(url) {
            return () => api("/api/favorites", {
                method: "POST",
                body: JSON.stringify({ url }),
            });
        },
        remove_from_favorites(url) {
            return () => api("/api/favorites", {
                method: "DELETE",
                body: JSON.stringify({ url }),
            });
        },
        add_many_to_favorites(urls) {
            return () => api("/api/favorites/many", {
                method: "POST",
                body: JSON.stringify({ urls: Array.isArray(urls) ? urls : [] }),
            });
        },

        start_scraping(location, keyword, pages_str, filter_strength, headless, platform) {
            return async () => {
                const job = await api("/api/start_scraping", {
                    method: "POST",
                    body: JSON.stringify({
                        location,
                        keyword,
                        pages_str,
                        filter_strength,
                        headless,
                        platform,
                    }),
                });
                pollJob(job.job_id);
                return job;
            };
        },
    };
})();
