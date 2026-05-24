let currentLeads = [];
let blacklist = new Set();
let favorites = new Set();
let isGenerating = false;

const platformLabels = {
    instagram: "Instagram",
    linkedin: "LinkedIn Profile",
    facebook: "Facebook",
    tiktok: "TikTok",
    youtube: "YouTube",
    x: "X / Twitter",
    pinterest: "Pinterest",
    xing: "Xing",
};

function getSelectedPlatform() {
    return document.getElementById("platform")?.value || "instagram";
}

function labelForPlatform(platform) {
    return platformLabels[platform] || "Profile";
}

function parseUrl(url) {
    let value = String(url || "").trim();
    if (!value) return null;
    if (!/^https?:\/\//i.test(value)) value = `https://${value.replace(/^\/+/, "")}`;
    try {
        return new URL(value);
    } catch {
        return null;
    }
}

function pathParts(parsed) {
    return parsed.pathname.split("/").filter(Boolean).map(part => decodeURIComponent(part));
}

function detectPlatformFromUrl(url) {
    const parsed = parseUrl(url);
    if (!parsed) return getSelectedPlatform();
    const host = parsed.hostname.toLowerCase().replace(/^www\./, "").replace(/^m\./, "").replace(/^de\./, "").replace(/^en\./, "");
    if (host.endsWith("instagram.com")) return "instagram";
    if (host.endsWith("linkedin.com")) return "linkedin";
    if (host.endsWith("facebook.com")) return "facebook";
    if (host.endsWith("tiktok.com")) return "tiktok";
    if (host.endsWith("youtube.com")) return "youtube";
    if (host.endsWith("x.com") || host.endsWith("twitter.com")) return "x";
    if (host.endsWith("pinterest.com")) return "pinterest";
    if (host.endsWith("xing.com")) return "xing";
    return getSelectedPlatform();
}

function normalizeUrl(url, preferredPlatform = null) {
    const raw = String(url || "").trim();
    if (!raw) return "";

    // Fallback für alte IG-Favoriten, falls nur der Username gespeichert wurde.
    if (/^[A-Za-z0-9_.]{3,30}$/.test(raw) && (preferredPlatform || getSelectedPlatform()) === "instagram") {
        return `https://www.instagram.com/${raw.toLowerCase()}/`;
    }

    const parsed = parseUrl(raw);
    if (!parsed) return raw;

    const platform = preferredPlatform || detectPlatformFromUrl(raw);
    const parts = pathParts(parsed);

    if (platform === "instagram" && parts[0]) {
        return `https://www.instagram.com/${parts[0].toLowerCase()}/`;
    }

    if (platform === "linkedin" && parts.length >= 2 && ["in", "company"].includes(parts[0].toLowerCase())) {
        return `https://www.linkedin.com/${parts[0].toLowerCase()}/${parts[1].toLowerCase()}/`;
    }

    if (platform === "facebook") {
        if (parsed.pathname.toLowerCase().startsWith("/profile.php") && parsed.searchParams.get("id")) {
            return `https://www.facebook.com/profile.php?id=${parsed.searchParams.get("id")}`;
        }
        if (parts[0]) return `https://www.facebook.com/${parts[0].toLowerCase()}/`;
    }

    if (platform === "tiktok" && parts[0]?.startsWith("@")) {
        return `https://www.tiktok.com/${parts[0].toLowerCase()}/`;
    }

    if (platform === "youtube" && parts[0]) {
        if (parts[0].startsWith("@")) return `https://www.youtube.com/${parts[0].toLowerCase()}/`;
        if (["channel", "c", "user"].includes(parts[0].toLowerCase()) && parts[1]) {
            return `https://www.youtube.com/${parts[0].toLowerCase()}/${parts[1]}/`;
        }
    }

    if (platform === "x" && parts[0]) {
        return `https://x.com/${parts[0].toLowerCase()}/`;
    }

    if (platform === "pinterest" && parts[0]) {
        return `https://www.pinterest.com/${parts[0].toLowerCase()}/`;
    }

    if (platform === "xing" && parts.length >= 2 && parts[0].toLowerCase() === "profile") {
        return `https://www.xing.com/profile/${parts[1]}`;
    }

    return parsed.href;
}

function displayNameFromUrl(url) {
    const normalized = normalizeUrl(url);
    const platform = detectPlatformFromUrl(normalized);
    const parsed = parseUrl(normalized);
    if (!parsed) return "Profil";
    const parts = pathParts(parsed);

    if (["instagram", "tiktok", "x", "youtube"].includes(platform)) {
        const handle = parts[0]?.startsWith("@") ? parts[0] : (platform === "youtube" && ["channel", "c", "user"].includes(parts[0]) ? parts.slice(0, 2).join("/") : `@${parts[0] || "profil"}`);
        return handle;
    }
    if (platform === "linkedin" && parts.length >= 2) return `${parts[0]}/${parts[1]}`;
    if (platform === "facebook" && parsed.pathname.toLowerCase().startsWith("/profile.php")) return `profile:${parsed.searchParams.get("id") || "facebook"}`;
    if (platform === "xing" && parts.length >= 2) return parts[1].replaceAll("_", " ");
    return parts[0] || "Profil";
}

function csvEscape(value) {
    return `"${String(value ?? "").replace(/"/g, '""')}"`;
}

function cleanStatus(msg) {
    return String(msg || "")
        .replace(/^\[[^\]]+\]\s*/, "")
        .replace(/[🚀📊🔍✅❌⚠️⭐☆✓↺👁️🍪ℹ️🌐🧹🚫]/g, "")
        .replace(/\s+/g, " ")
        .trim();
}

function setStatus(message = "bereit", type = "info") {
    const statusText = document.getElementById("statusText");
    const statusHint = document.getElementById("statusHint");
    const statusPill = document.getElementById("statusPill");

    const short = cleanStatus(message).toLowerCase() || "bereit";
    const soft = short.length > 54 ? `${short.slice(0, 54)}…` : short;

    if (statusText) statusText.textContent = type === "error" ? "check" : (isGenerating ? "scanning" : "bereit");
    if (statusHint) statusHint.textContent = soft;
    if (statusPill) {
        statusPill.classList.toggle("is-loading", isGenerating);
        statusPill.dataset.type = type;
    }
}

function updateResultsTitle(platform = getSelectedPlatform()) {
    const title = document.getElementById("resultsTitle");
    if (!title) return;
    const label = labelForPlatform(platform);
    const noun = platform === "linkedin" ? label : `${label} Profile`;
    title.textContent = `Gefundene ${noun}`;
}

eel.expose(add_log);
function add_log(msg, type = "info") {
    const logDiv = document.getElementById("logPanel");
    if (logDiv) {
        const entry = document.createElement("div");
        entry.className = `log-entry log-${type}`;
        entry.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
        logDiv.appendChild(entry);
        while (logDiv.children.length > 12) logDiv.removeChild(logDiv.firstChild);
    }
    setStatus(msg, type);
}

eel.expose(display_results);
function display_results(leads) {
    const selectedPlatform = getSelectedPlatform();
    currentLeads = Array.isArray(leads) ? leads.map(lead => {
        const platform = lead.platform || selectedPlatform;
        return {
            ...lead,
            platform,
            platform_label: lead.platform_label || labelForPlatform(platform),
            url: normalizeUrl(lead.url, platform),
            profile_name: lead.profile_name || displayNameFromUrl(lead.url),
        };
    }) : [];
    isGenerating = false;
    setGeneratingState(false);
    updateResultsTitle(currentLeads[0]?.platform || selectedPlatform);
    document.getElementById("resultsCard").style.display = "block";
    document.getElementById("progressText").textContent = `${currentLeads.length} Profile`;
    setStatus(currentLeads.length ? `${currentLeads.length} neue Leads gefunden` : "keine neuen Leads gefunden", currentLeads.length ? "success" : "warning");
    renderTable();
}

eel.expose(update_progress);
function update_progress(current, total) {
    const progressText = document.getElementById("progressText");
    if (progressText) progressText.textContent = `${current}/${total}`;
    setStatus(`Seite ${current} von ${total}`, "info");
}

function resetCurrentGeneration() {
    currentLeads = [];
    updateResultsTitle();
    document.getElementById("resultsCard").style.display = "block";
    document.getElementById("tableBody").innerHTML = "";
    document.getElementById("statsContainer").innerHTML = `
        <div class="stat-card">0 Profile</div>
        <div class="stat-card">scan läuft</div>
    `;
    document.getElementById("progressText").textContent = "";
    setStatus("scan startet", "info");
}

function setGeneratingState(active) {
    isGenerating = active;
    const startBtn = document.getElementById("startBtn");
    const loadingPanel = document.getElementById("loadingPanel");
    const statusPill = document.getElementById("statusPill");

    startBtn.disabled = active;
    startBtn.textContent = active ? "⏳ SCANNING..." : "🚀 START EXTRACTION";
    loadingPanel.classList.toggle("is-loading", active);
    statusPill.classList.toggle("is-loading", active);

    if (!active && !document.getElementById("statusHint").textContent.trim()) {
        setStatus("bereit", "info");
    }
}

async function refreshLists() {
    blacklist = new Set((await eel.get_blacklist()()).map(url => normalizeUrl(url)));
    favorites = new Set((await eel.get_favorites()()).map(url => normalizeUrl(url)));
}

function favoriteLeadObjects() {
    return Array.from(favorites).map(url => {
        const platform = detectPlatformFromUrl(url);
        return {
            url,
            username: displayNameFromUrl(url),
            profile_name: displayNameFromUrl(url),
            platform,
            platform_label: labelForPlatform(platform),
            relevance: "high",
            score: 100,
            reason: "Gespeicherter Favorit",
            source: "favorite",
        };
    });
}

function getVisibleLeads() {
    const hideDone = document.getElementById("hideDoneCheckbox").checked;
    const showFavorites = document.getElementById("onlyFavoritesCheckbox")?.checked;

    const base = showFavorites ? favoriteLeadObjects() : currentLeads;

    return base.filter(lead => {
        const url = normalizeUrl(lead.url, lead.platform);
        // Wenn „Erledigte ausblenden“ aktiv ist, verschwinden Blacklist-Leads komplett — auch in Favoriten.
        if (hideDone && blacklist.has(url)) return false;
        return true;
    });
}

function fitLabel(relevance) {
    return relevance === "high" ? "★★★★★ Hoch" : "★★★☆☆ Mittel";
}

function scoreNumber(score) {
    const n = Number(score);
    if (!Number.isFinite(n)) return 0;
    return Math.max(0, Math.min(100, Math.round(n)));
}

async function renderTable() {
    await refreshLists();

    const tbody = document.getElementById("tableBody");
    tbody.innerHTML = "";

    const showFavorites = document.getElementById("onlyFavoritesCheckbox")?.checked;
    const visibleLeads = getVisibleLeads();
    const currentDone = currentLeads.filter(lead => blacklist.has(normalizeUrl(lead.url, lead.platform))).length;
    const currentFavorites = currentLeads.filter(lead => favorites.has(normalizeUrl(lead.url, lead.platform))).length;

    document.getElementById("statsContainer").innerHTML = showFavorites ? `
        <div class="stat-card">Favoriten: ${favorites.size}</div>
        <div class="stat-card">Angezeigt: ${visibleLeads.length}</div>
    ` : `
        <div class="stat-card">Insgesamt: ${currentLeads.length}</div>
        <div class="stat-card">Angezeigt: ${visibleLeads.length}</div>
        <div class="stat-card">Favoriten: ${currentFavorites}</div>
        <div class="stat-card">Erledigt: ${currentDone}</div>
    `;

    if (!visibleLeads.length) {
        const row = tbody.insertRow();
        const cell = row.insertCell(0);
        cell.colSpan = 4;
        cell.className = "empty-row";
        cell.innerText = showFavorites ? "Keine Favoriten gespeichert" : (currentLeads.length ? "Keine sichtbaren Profile" : "Noch keine Profile gefunden");
        return;
    }

    for (let lead of visibleLeads) {
        const url = normalizeUrl(lead.url, lead.platform);
        const isDone = blacklist.has(url);
        const isFavorite = favorites.has(url);
        const score = scoreNumber(lead.score);
        const platform = lead.platform || detectPlatformFromUrl(url);
        const displayName = lead.profile_name || lead.username || displayNameFromUrl(url);

        const row = tbody.insertRow();
        if (isDone) row.classList.add("done-row");
        if (isFavorite) row.classList.add("favorite-row");

        const profileCell = row.insertCell(0);
        const openLink = document.createElement("button");
        openLink.className = "link-button";
        openLink.title = "Öffnen und automatisch abhaken";
        openLink.onclick = () => openLead(url);
        openLink.innerHTML = `
            <span class="lead-main">
                <strong>${displayName}</strong>
                <span>${url}</span>
            </span>
            <span class="platform-mini">${labelForPlatform(platform)}</span>
        `;
        profileCell.appendChild(openLink);

        const relevanceCell = row.insertCell(1);
        relevanceCell.innerHTML = `<span class="badge-${lead.relevance}">${fitLabel(lead.relevance)}</span>`;

        const scoreCell = row.insertCell(2);
        scoreCell.innerHTML = `
            <div class="score-wrap">
                <div class="score-top"><span>${score}</span><small>${lead.reason || "match"}</small></div>
                <div class="score-bar" style="--score-width:${score}%"><span></span></div>
            </div>
        `;

        const actionCell = row.insertCell(3);
        actionCell.innerHTML = `<div class="row-actions"></div>`;
        const actionWrap = actionCell.querySelector(".row-actions");

        const favBtn = document.createElement("button");
        favBtn.className = isFavorite ? "action-btn favorite-active" : "action-btn";
        favBtn.textContent = isFavorite ? "★" : "☆";
        favBtn.title = "Favorit";
        favBtn.onclick = () => toggleFavorite(url);
        actionWrap.appendChild(favBtn);

        const doneBtn = document.createElement("button");
        doneBtn.className = isDone ? "action-btn done-active" : "action-btn";
        doneBtn.textContent = isDone ? "↺" : "✓";
        doneBtn.title = "Erledigt";
        doneBtn.onclick = () => toggleDone(url);
        actionWrap.appendChild(doneBtn);
    }
}

async function openLead(url) {
    const normalized = normalizeUrl(url);
    window.open(normalized, "_blank", "noopener,noreferrer");
    await eel.add_to_blacklist(normalized)();
    add_log(`Lead geöffnet: ${normalized}`, "info");
    renderTable();
}

async function toggleDone(url) {
    const normalized = normalizeUrl(url);
    if (blacklist.has(normalized)) {
        await eel.remove_from_blacklist(normalized)();
        add_log("Lead wieder aktiv", "info");
    } else {
        await eel.add_to_blacklist(normalized)();
        add_log("Lead erledigt", "success");
    }
    renderTable();
}

async function toggleFavorite(url) {
    const normalized = normalizeUrl(url);
    if (favorites.has(normalized)) {
        await eel.remove_from_favorites(normalized)();
        add_log("Favorit entfernt", "info");
    } else {
        await eel.add_to_favorites(normalized)();
        add_log("Favorit gespeichert", "success");
    }
    renderTable();
}

async function favoriteAllVisible() {
    await refreshLists();
    const urls = getVisibleLeads().map(lead => normalizeUrl(lead.url, lead.platform));
    if (!urls.length) {
        add_log("keine sichtbaren Leads", "warning");
        return;
    }
    const result = await eel.add_many_to_favorites(urls)();
    add_log(`${result.added} neue Favoriten`, "success");
    renderTable();
}

function toggleSettings(force) {
    const panel = document.getElementById("settingsPanel");
    if (!panel) return;
    const open = typeof force === "boolean" ? force : !panel.classList.contains("is-open");
    panel.classList.toggle("is-open", open);
    panel.setAttribute("aria-hidden", open ? "false" : "true");
}

async function resetBlacklistFromSettings() {
    const ok = window.confirm("Blacklist wirklich resetten? Danach werden erledigte/geöffnete Leads wieder als neu angezeigt.");
    if (!ok) return;
    const result = await eel.reset_blacklist()();
    add_log(`${result.removed || 0} Blacklist-Einträge gelöscht`, "success");
    renderTable();
}

function exportCurrentLeads() {
    const exportData = getVisibleLeads();
    if (!exportData.length) return add_log("Keine Daten zum Export", "warning");

    const header = ["Plattform", "URL", "Name", "Username", "Relevanz", "Score", "Bewertung", "Favorit", "Erledigt"];
    const rows = exportData.map(lead => {
        const url = normalizeUrl(lead.url, lead.platform);
        return [
            lead.platform_label || labelForPlatform(lead.platform || detectPlatformFromUrl(url)),
            url,
            lead.profile_name || displayNameFromUrl(url),
            lead.username || "",
            lead.relevance || "",
            lead.score ?? "",
            lead.reason || "",
            favorites.has(url) ? "ja" : "nein",
            blacklist.has(url) ? "ja" : "nein",
        ].map(csvEscape).join(",");
    });

    const csv = header.map(csvEscape).join(",") + "\n" + rows.join("\n");
    const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `leads_${Date.now()}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
    add_log(`CSV exportiert (${exportData.length} Profile)`, "success");
}

document.getElementById("startBtn").onclick = async () => {
    if (isGenerating) return;

    const platform = getSelectedPlatform();
    const location = document.getElementById("location").value;
    const keyword = document.getElementById("keyword").value;
    const pages = document.getElementById("pages").value;
    const filterStrength = document.getElementById("filterStrength").value;
    const headless = document.getElementById("headless").value;

    resetCurrentGeneration();
    setGeneratingState(true);
    add_log(`🚀 Starte automatisierte ${labelForPlatform(platform)}-Extraktion...`, "info");
    await eel.start_scraping(location, keyword, pages, filterStrength, headless, platform)();
};

document.getElementById("exportBtn").onclick = exportCurrentLeads;
document.getElementById("favoriteAllBtn").onclick = favoriteAllVisible;
document.getElementById("settingsBtn").onclick = () => toggleSettings();
document.getElementById("closeSettingsBtn").onclick = () => toggleSettings(false);
document.getElementById("resetBlacklistBtn").onclick = resetBlacklistFromSettings;
document.getElementById("hideDoneCheckbox").addEventListener("change", () => renderTable());
document.getElementById("onlyFavoritesCheckbox").addEventListener("change", () => renderTable());
document.getElementById("platform")?.addEventListener("change", () => updateResultsTitle());

setStatus("bereit", "info");
updateResultsTitle();
refreshLists();
