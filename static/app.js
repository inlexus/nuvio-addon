let registeredProviders = [];

function base64UrlEncode(str) {
    return btoa(unescape(encodeURIComponent(str)))
        .replace(/\+/g, '-')
        .replace(/\//g, '_')
        .replace(/=+$/, '');
}

function escapeAttr(val) {
    return String(val ?? "")
        .replace(/&/g, "&amp;")
        .replace(/"/g, "&quot;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}

function getConfiguration() {
    const addonName = document.getElementById("addonName")?.value.trim() || "Nuvio Free Torrents";
    const minSeeds = parseInt(document.getElementById("minSeeds")?.value) || 1;
    const maxStreams = parseInt(document.getElementById("maxStreams")?.value) || 12;
    const sortBy = document.getElementById("sortBy")?.value || "seeds";
    const excludeCam = document.getElementById("excludeCam")?.checked ?? true;

    const qualities = [];
    if (document.getElementById("q_4k")?.checked) qualities.push("4k");
    if (document.getElementById("q_1080p")?.checked) qualities.push("1080p");
    if (document.getElementById("q_720p")?.checked) qualities.push("720p");
    if (document.getElementById("q_480p")?.checked) qualities.push("480p");

    const enabledProviders = [];
    const providerExtras = {};

    document.querySelectorAll(".builtin-provider-box").forEach(box => {
        const pid = box.dataset.providerId;
        const domainsKey = box.dataset.domainsKey;
        const toggleKey = box.dataset.catalogToggleKey;

        if (box.querySelector(".provider-toggle")?.checked) {
            enabledProviders.push(pid);
        }
        const domInput = box.querySelector(".provider-domains-input");
        if (domainsKey && domInput) {
            providerExtras[domainsKey] = domInput.value.trim();
        }
        const catToggle = box.querySelector(".provider-catalog-toggle");
        if (toggleKey && catToggle) {
            providerExtras[toggleKey] = catToggle.checked;
        }
    });

    const customSources = [];
    document.querySelectorAll(".custom-source-box").forEach(card => {
        const id = card.dataset.id || `custom_${Date.now()}_${Math.random().toString(36).substr(2, 4)}`;
        const name = card.querySelector(".source-title")?.innerText.trim() || "Nguồn riêng";
        const type = card.dataset.type || "torznab";
        const icon = card.dataset.icon || "🌐";
        const url = card.querySelector(".custom-domain-input")?.value.trim() || "";
        const enabled = card.querySelector(".src-custom-toggle")?.checked ?? true;

        let headersObj = undefined;
        if (card.dataset.headers) {
            try { headersObj = JSON.parse(card.dataset.headers); } catch (e) {}
        }
        let mappingObj = undefined;
        if (card.dataset.mapping) {
            try { mappingObj = JSON.parse(card.dataset.mapping); } catch (e) {}
        }

        if (url) {
            const srcObj = { id, name, type, icon, url, enabled };
            if (headersObj) srcObj.headers = headersObj;
            if (mappingObj) srcObj.mapping = mappingObj;
            customSources.push(srcObj);
        }
    });

    return {
        addonName,
        minSeeds,
        maxStreams,
        sortBy,
        qualities,
        excludeCam,
        enabledProviders,
        ...providerExtras,
        customSources
    };
}

function updateManifestUrl() {
    const config = getConfiguration();
    const encoded = base64UrlEncode(JSON.stringify(config));
    const origin = window.location.origin;
    const manifestHttp = `${origin}/${encoded}/manifest.json`;

    const inputElem = document.getElementById("manifestUrl");
    if (inputElem) inputElem.value = manifestHttp;
}

async function testDomainValue(text, statusElem) {
    if (!statusElem) return;
    if (!text) {
        statusElem.className = "test-result error";
        statusElem.innerText = "✕ Vui lòng nhập ít nhất một URL";
        return;
    }

    statusElem.className = "test-result loading";
    statusElem.innerText = "⏳ Đang kiểm tra các tên miền...";

    try {
        const res = await fetch(`/api/test-connection?url=${encodeURIComponent(text)}`);
        const data = await res.json();
        const detailStr = (data.details || []).join(" • ");
        if (data.status === "ok") {
            statusElem.className = "test-result ok";
            statusElem.innerHTML = `✓ <strong>${data.message}</strong><br><small style="color:#94a3b8">${detailStr}</small>`;
        } else {
            statusElem.className = "test-result error";
            statusElem.innerHTML = `✕ <strong>${data.message}</strong><br><small style="color:#f87171">${detailStr}</small>`;
        }
    } catch (err) {
        statusElem.className = "test-result error";
        statusElem.innerText = `✕ Lỗi khi kiểm tra kết nối: ${err.message}`;
    }
}

async function testCustomCardSource(card, statusElem) {
    const url = card.querySelector(".custom-domain-input")?.value.trim() || "";
    if (!url) {
        statusElem.className = "test-result error";
        statusElem.innerText = "✕ Vui lòng nhập URL trước khi kiểm tra";
        return;
    }

    statusElem.className = "test-result loading";
    statusElem.innerText = "⏳ Đang kiểm tra kết nối & tìm kiếm mẫu...";

    try {
        const cleanUrl = url.replace(/\{[^}]+\}/g, "test");
        const resConn = await fetch(`/api/test-connection?url=${encodeURIComponent(cleanUrl)}`);
        const connData = await resConn.json();

        const srcPayload = {
            id: card.dataset.id,
            name: card.querySelector(".source-title")?.innerText.trim() || "Custom",
            type: card.dataset.type || "torznab",
            url,
        };
        if (card.dataset.headers) {
            try { srcPayload.headers = JSON.parse(card.dataset.headers); } catch (e) {}
        }
        if (card.dataset.mapping) {
            try { srcPayload.mapping = JSON.parse(card.dataset.mapping); } catch (e) {}
        }

        const resSearch = await fetch("/api/test-custom-source", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ source: srcPayload, query: "Dune" })
        });
        const searchData = await resSearch.json();

        if (searchData.count > 0) {
            statusElem.className = "test-result ok";
            statusElem.innerHTML = `✓ <strong>${searchData.message}</strong><br><small style="color:#94a3b8">${(searchData.samples || []).join(" • ")}</small>`;
        } else if (connData.status === "ok") {
            statusElem.className = "test-result ok";
            statusElem.innerText = `✓ Kết nối tốt (${connData.message}), chưa khớp từ khóa mẫu 'Dune'`;
        } else {
            statusElem.className = "test-result error";
            statusElem.innerText = `✕ ${connData.message}`;
        }
    } catch (e) {
        statusElem.className = "test-result error";
        statusElem.innerText = "✕ Không thể gửi yêu cầu kiểm tra";
    }
}

function getPillStyle(pillClass) {
    if (pillClass === "hls") {
        return 'style="background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.3);"';
    }
    if (pillClass === "donghua") {
        return 'style="background: rgba(168, 85, 247, 0.15); color: #c084fc; border: 1px solid rgba(168, 85, 247, 0.3);"';
    }
    return "";
}

function renderBuiltinProviderCard(p, cfg) {
    const grid = document.getElementById("sourcesGrid");
    const addNewCard = document.getElementById("addNewCardBtn");
    if (!grid) return;

    const enabledList = cfg.enabledProviders || [];
    const isEnabled = enabledList.includes(p.id);
    const domainVal = cfg[p.domainsKey] || p.defaultDomains || "";
    const catalogChecked = p.catalogToggleKey ? (cfg[p.catalogToggleKey] ?? true) : true;

    const card = document.createElement("div");
    card.className = "source-box builtin-provider-box";
    card.id = `box_${p.id}`;
    card.dataset.providerId = p.id;
    card.dataset.domainsKey = p.domainsKey;
    card.dataset.catalogToggleKey = p.catalogToggleKey || "";

    const pillAttr = getPillStyle(p.pillClass);
    const catalogHtml = p.hasCatalogToggle ? `
        <div style="margin-top: 10px;">
            <label class="checkbox-item" style="font-size: 0.82rem; color: #94a3b8; display: flex; align-items: center; gap: 8px; cursor: pointer;">
                <input type="checkbox" class="provider-catalog-toggle" ${catalogChecked ? "checked" : ""}>
                <span>${escapeAttr(p.catalogToggleLabel)}</span>
            </label>
        </div>
    ` : "";

    card.innerHTML = `
        <div class="source-top">
            <div class="source-title-wrap">
                <span class="source-icon">${p.icon || "🌐"}</span>
                <div>
                    <div class="source-title">${escapeAttr(p.name)}</div>
                    <span class="type-pill ${escapeAttr(p.pillClass)}" ${pillAttr}>${escapeAttr(p.pillLabel)}</span>
                </div>
            </div>
            <label class="switch" title="Bật / Tắt nguồn này">
                <input type="checkbox" class="provider-toggle" ${isEnabled ? "checked" : ""}>
                <span class="slider"></span>
            </label>
        </div>
        <div class="source-content">
            <label>${escapeAttr(p.domainsLabel || "Tên miền / Mirrors:")}</label>
            <div class="input-with-btn">
                <input type="text" class="provider-domains-input" value="${escapeAttr(domainVal)}">
                <button type="button" class="btn-test">⚡ Kiểm tra</button>
            </div>
            <div class="test-result"></div>
            ${catalogHtml}
        </div>
    `;

    card.querySelector(".provider-toggle")?.addEventListener("change", updateManifestUrl);
    card.querySelector(".provider-domains-input")?.addEventListener("input", updateManifestUrl);
    card.querySelector(".provider-catalog-toggle")?.addEventListener("change", updateManifestUrl);

    const testBtn = card.querySelector(".btn-test");
    const statusElem = card.querySelector(".test-result");
    testBtn?.addEventListener("click", () => {
        const val = card.querySelector(".provider-domains-input")?.value.trim() || "";
        testDomainValue(val, statusElem);
    });

    if (addNewCard) {
        grid.insertBefore(card, addNewCard);
    } else {
        grid.appendChild(card);
    }
}

function renderCustomSourceCard(source) {
    const grid = document.getElementById("sourcesGrid");
    const addNewCard = document.getElementById("addNewCardBtn");
    if (!grid) return;

    const id = source.id || `custom_${Date.now()}_${Math.random().toString(36).substr(2, 4)}`;
    const name = source.name || "Nguồn riêng";
    const type = source.type || "torznab";
    let icon = source.icon || "🌐";
    const url = source.url || "";
    const enabled = source.enabled !== false;

    if (!source.icon) {
        const lowerName = name.toLowerCase();
        if (lowerName.includes("nyaa") || lowerName.includes("sukebei") || lowerName.includes("anime")) icon = "🌸";
        else if (lowerName.includes("prowlarr") || lowerName.includes("jackett")) icon = "⚡";
        else if (lowerName.includes("movie") || lowerName.includes("phim")) icon = "🎬";
    }

    let typeLabel = "Torznab XML";
    let pillClass = "all";
    if (type === "rss") {
        typeLabel = "Torrent RSS";
        pillClass = "anime";
    } else if (type === "json") {
        typeLabel = "JSON API";
        pillClass = "movie";
    }

    const card = document.createElement("div");
    card.className = "source-box custom-source-box";
    card.dataset.id = id;
    card.dataset.type = type;
    card.dataset.icon = icon;
    if (source.headers) card.dataset.headers = JSON.stringify(source.headers);
    if (source.mapping) card.dataset.mapping = JSON.stringify(source.mapping);

    card.innerHTML = `
        <div class="source-top">
            <div class="source-title-wrap">
                <span class="source-icon">${icon}</span>
                <div>
                    <div class="source-title" contenteditable="true" title="Bấm vào để đổi tên nguồn">${escapeAttr(name)}</div>
                    <span class="type-pill ${pillClass}">${typeLabel}</span>
                </div>
            </div>
            <div class="source-actions-top">
                <button type="button" class="btn-delete-card" title="Xóa nguồn này khỏi lưới">🗑️</button>
                <label class="switch" title="Bật / Tắt nguồn này">
                    <input type="checkbox" class="src-custom-toggle" ${enabled ? "checked" : ""}>
                    <span class="slider"></span>
                </label>
            </div>
        </div>
        <div class="source-content">
            <label>URL API / Tên miền Mirrors (hỗ trợ {query}, {imdb}):</label>
            <div class="input-with-btn">
                <input type="text" class="custom-domain-input" value="${escapeAttr(url)}" placeholder="Nhập link API hoặc domain...">
                <button type="button" class="btn-test">⚡ Kiểm tra</button>
            </div>
            <div class="test-result"></div>
        </div>
    `;

    const titleElem = card.querySelector(".source-title");
    const toggleElem = card.querySelector(".src-custom-toggle");
    const inputElem = card.querySelector(".custom-domain-input");
    const deleteBtn = card.querySelector(".btn-delete-card");
    const testBtn = card.querySelector(".btn-test");
    const testStatus = card.querySelector(".test-result");

    titleElem?.addEventListener("blur", updateManifestUrl);
    toggleElem?.addEventListener("change", updateManifestUrl);
    inputElem?.addEventListener("input", updateManifestUrl);

    deleteBtn?.addEventListener("click", () => {
        if (confirm(`Bạn có chắc muốn xóa nguồn "${titleElem.innerText.trim()}" khỏi lưới không?`)) {
            card.remove();
            updateManifestUrl();
        }
    });

    testBtn?.addEventListener("click", () => {
        testCustomCardSource(card, testStatus);
    });

    if (addNewCard) {
        grid.insertBefore(card, addNewCard);
    } else {
        grid.appendChild(card);
    }

    updateManifestUrl();
}

function openAddSourceModal(preset = "custom") {
    const modal = document.getElementById("addSourceModal");
    if (!modal) return;

    document.getElementById("modalSrcName").value = "";
    document.getElementById("modalSrcUrl").value = "";
    document.getElementById("modalSrcType").value = "torznab";
    document.getElementById("modalSrcIcon").value = "🌐";
    if (document.getElementById("modalSrcHeaders")) document.getElementById("modalSrcHeaders").value = "";
    if (document.getElementById("modalSrcItemsPath")) document.getElementById("modalSrcItemsPath").value = "";
    if (document.getElementById("modalSrcUrlField")) document.getElementById("modalSrcUrlField").value = "";

    if (preset === "torznab") {
        applyModalPreset("prowlarr");
    }

    modal.classList.add("active");
    setTimeout(() => document.getElementById("modalSrcName")?.focus(), 100);
}

function closeAddSourceModal() {
    document.getElementById("addSourceModal")?.classList.remove("active");
}

function applyModalPreset(presetType) {
    const nameInput = document.getElementById("modalSrcName");
    const typeSelect = document.getElementById("modalSrcType");
    const iconSelect = document.getElementById("modalSrcIcon");
    const urlInput = document.getElementById("modalSrcUrl");

    if (presetType === "prowlarr") {
        nameInput.value = "Prowlarr Torznab";
        typeSelect.value = "torznab";
        iconSelect.value = "⚡";
        urlInput.value = "http://localhost:9696/api/v2.0/indexers/all/results/torznab/api?apikey=YOUR_KEY&t=movie&imdbid={imdb}";
    } else if (presetType === "jackett") {
        nameInput.value = "Jackett Torznab";
        typeSelect.value = "torznab";
        iconSelect.value = "⚡";
        urlInput.value = "http://localhost:9117/api/v2.0/indexers/all/results/torznab/api?apikey=YOUR_KEY&t=movie&imdbid={imdb}";
    } else if (presetType === "anime_rss") {
        nameInput.value = "Nyaa / Sukebei RSS";
        typeSelect.value = "rss";
        iconSelect.value = "🌸";
        urlInput.value = "https://nyaa.si/?page=rss&q={query}";
    } else if (presetType === "json") {
        nameInput.value = "Custom JSON API";
        typeSelect.value = "json";
        iconSelect.value = "🌐";
        urlInput.value = "https://api.example.com/torrents?search={query}";
    }
}

function confirmAddSource() {
    const name = document.getElementById("modalSrcName").value.trim() || "Nguồn mới";
    const type = document.getElementById("modalSrcType").value;
    const icon = document.getElementById("modalSrcIcon").value;
    const url = document.getElementById("modalSrcUrl").value.trim();

    if (!url) {
        alert("Vui lòng nhập đường dẫn URL / API trước khi thêm!");
        document.getElementById("modalSrcUrl").focus();
        return;
    }

    const source = { name, type, icon, url, enabled: true };
    const headersRaw = document.getElementById("modalSrcHeaders")?.value.trim();
    if (headersRaw) {
        try { source.headers = JSON.parse(headersRaw); } catch (e) {}
    }
    const itemsPath = document.getElementById("modalSrcItemsPath")?.value.trim();
    const urlField = document.getElementById("modalSrcUrlField")?.value.trim();
    if (itemsPath || urlField) {
        source.mapping = {};
        if (itemsPath) source.mapping.items_path = itemsPath;
        if (urlField) source.mapping.url_field = urlField;
    }

    renderCustomSourceCard(source);
    closeAddSourceModal();
}

async function copyToClipboard(text, inputElem) {
    if (!text && inputElem) text = inputElem.value;
    if (!text) return false;

    if (navigator.clipboard && window.isSecureContext) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (e) {}
    }

    try {
        if (inputElem) {
            inputElem.removeAttribute("readonly");
            inputElem.focus();
            inputElem.select();
            inputElem.setSelectionRange(0, 99999);
            const ok = document.execCommand("copy");
            inputElem.setAttribute("readonly", "readonly");
            if (ok) return true;
        }
    } catch (e) {}

    try {
        const temp = document.createElement("textarea");
        temp.value = text;
        temp.style.position = "fixed";
        temp.style.left = "-9999px";
        document.body.appendChild(temp);
        temp.select();
        const ok = document.execCommand("copy");
        document.body.removeChild(temp);
        if (ok) return true;
    } catch (e) {}

    window.prompt("Vui lòng nhấn Ctrl+C để sao chép:", text);
    return true;
}

async function loadInitialConfig() {
    try {
        const [provRes, cfgRes] = await Promise.all([
            fetch("/api/providers"),
            fetch("/api/get-config"),
        ]);

        if (provRes.ok) {
            const pData = await provRes.json();
            registeredProviders = pData.providers || [];
        }

        const cfg = cfgRes.ok ? await cfgRes.json() : {};

        if (cfg.addonName && document.getElementById("addonName")) document.getElementById("addonName").value = cfg.addonName;
        if (cfg.minSeeds !== undefined && document.getElementById("minSeeds")) document.getElementById("minSeeds").value = cfg.minSeeds;
        if (cfg.maxStreams !== undefined && document.getElementById("maxStreams")) document.getElementById("maxStreams").value = cfg.maxStreams;
        if (cfg.sortBy && document.getElementById("sortBy")) document.getElementById("sortBy").value = cfg.sortBy;
        if (document.getElementById("excludeCam")) document.getElementById("excludeCam").checked = cfg.excludeCam ?? true;

        const quals = cfg.qualities || ["4k", "1080p", "720p", "480p"];
        if (document.getElementById("q_4k")) document.getElementById("q_4k").checked = quals.includes("4k");
        if (document.getElementById("q_1080p")) document.getElementById("q_1080p").checked = quals.includes("1080p");
        if (document.getElementById("q_720p")) document.getElementById("q_720p").checked = quals.includes("720p");
        if (document.getElementById("q_480p")) document.getElementById("q_480p").checked = quals.includes("480p");

        document.querySelectorAll(".builtin-provider-box, .custom-source-box").forEach(el => el.remove());

        registeredProviders.forEach(p => renderBuiltinProviderCard(p, cfg));

        const countLabel = document.getElementById("providerCountLabel");
        if (countLabel) {
            countLabel.innerText = `${registeredProviders.length} Nguồn tự động`;
        }

        if (Array.isArray(cfg.customSources)) {
            cfg.customSources.forEach(s => renderCustomSourceCard(s));
        }
    } catch (e) {
        console.log("Không thể nạp config:", e);
    }
    updateManifestUrl();
}

document.addEventListener("DOMContentLoaded", () => {
    loadInitialConfig();

    const hostLabel = document.getElementById("serverHostLabel");
    if (hostLabel) hostLabel.innerText = window.location.host;

    document.querySelectorAll("input, select").forEach(input => {
        input.addEventListener("input", updateManifestUrl);
        input.addEventListener("change", updateManifestUrl);
    });

    const fixedInput = document.getElementById("fixedManifestUrl");
    const fixedInstall = document.getElementById("installFixedBtn");
    if (fixedInput) fixedInput.value = `${window.location.origin}/manifest.json`;
    if (fixedInstall) fixedInstall.href = `stremio://${window.location.host}/manifest.json`;

    const saveBtn = document.getElementById("saveConfigBtn");
    const saveStatus = document.getElementById("saveStatus");
    saveBtn?.addEventListener("click", async () => {
        const config = getConfiguration();
        const origText = saveBtn.innerHTML;
        saveBtn.innerHTML = `<span class="btn-icon">⏳</span> ĐANG LƯU CẤU HÌNH...`;
        saveBtn.disabled = true;

        if (saveStatus) {
            saveStatus.className = "save-status-msg";
            saveStatus.innerText = "⏳ Đang gửi dữ liệu cấu hình lên máy chủ...";
        }

        try {
            const res = await fetch("/api/save-config", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(config)
            });
            const data = await res.json();
            if (data.status === "ok") {
                saveBtn.innerHTML = `<span class="btn-icon">✓</span> ĐÃ LƯU THÀNH CÔNG!`;
                saveBtn.style.background = "linear-gradient(135deg, #10b981, #059669)";
                if (saveStatus) {
                    saveStatus.className = "save-status-msg ok";
                    saveStatus.innerHTML = `✓ <strong>Đã lưu thành công!</strong> Tên Addon: <em>"${escapeAttr(config.addonName)}"</em>. Nuvio sẽ áp dụng ngay.`;
                }
                setTimeout(() => {
                    saveBtn.innerHTML = origText;
                    saveBtn.style.background = "";
                    saveBtn.disabled = false;
                    if (saveStatus) saveStatus.innerText = "";
                }, 3500);
            } else {
                saveBtn.innerHTML = `<span class="btn-icon">✕</span> LỖI KHI LƯU`;
                saveBtn.disabled = false;
                if (saveStatus) {
                    saveStatus.className = "save-status-msg error";
                    saveStatus.innerText = `✕ Lỗi: ${data.message}`;
                }
            }
        } catch (err) {
            saveBtn.innerHTML = `<span class="btn-icon">✕</span> LỖI MẠNG`;
            saveBtn.disabled = false;
            if (saveStatus) {
                saveStatus.className = "save-status-msg error";
                saveStatus.innerText = `✕ Không thể kết nối tới server: ${err.message}`;
            }
        }
    });

    const copyFixedBtn = document.getElementById("copyFixedBtn");
    copyFixedBtn?.addEventListener("click", async () => {
        const input = document.getElementById("fixedManifestUrl");
        const ok = await copyToClipboard(input ? input.value : `${window.location.origin}/manifest.json`, input);
        if (ok) {
            const orig = copyFixedBtn.innerText;
            copyFixedBtn.innerText = "✓ Đã Sao Chép Link!";
            copyFixedBtn.style.backgroundColor = "#10b981";
            setTimeout(() => {
                copyFixedBtn.innerText = orig;
                copyFixedBtn.style.backgroundColor = "";
            }, 2500);
        }
    });

    const copyBtn = document.getElementById("copyBtn");
    copyBtn?.addEventListener("click", async () => {
        const manifestInput = document.getElementById("manifestUrl");
        if (!manifestInput?.value) return;
        const ok = await copyToClipboard(manifestInput.value, manifestInput);
        if (ok) {
            const originalText = copyBtn.innerText;
            copyBtn.innerText = "✓ Đã Sao Chép!";
            copyBtn.style.backgroundColor = "#10b981";
            setTimeout(() => {
                copyBtn.innerText = originalText;
                copyBtn.style.backgroundColor = "";
            }, 2500);
        }
    });

    const modalOverlay = document.getElementById("addSourceModal");
    modalOverlay?.addEventListener("click", (e) => {
        if (e.target === modalOverlay) closeAddSourceModal();
    });
});
