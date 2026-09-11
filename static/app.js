// Base64 URL Safe Encoder
function base64UrlEncode(str) {
    return btoa(unescape(encodeURIComponent(str)))
        .replace(/\+/g, '-')
        .replace(/\//g, '_')
        .replace(/=+$/, '');
}

// Lấy toàn bộ cấu hình từ giao diện Studio
function getConfiguration() {
    const addonName = document.getElementById("addonName")?.value.trim() || "Nuvio Free Torrents";
    const minSeeds = parseInt(document.getElementById("minSeeds")?.value) || 1;
    const maxStreams = parseInt(document.getElementById("maxStreams")?.value) || 12;
    const sortBy = document.getElementById("sortBy")?.value || "seeds";
    const excludeCam = document.getElementById("excludeCam")?.checked ?? true;

    // Qualities
    const qualities = [];
    if (document.getElementById("q_4k")?.checked) qualities.push("4k");
    if (document.getElementById("q_1080p")?.checked) qualities.push("1080p");
    if (document.getElementById("q_720p")?.checked) qualities.push("720p");
    if (document.getElementById("q_480p")?.checked) qualities.push("480p");

    // 5 Nguồn tích hợp sẵn
    const enabledProviders = [];
    if (document.getElementById("src_yts")?.checked) enabledProviders.push("yts");
    if (document.getElementById("src_tpb")?.checked) enabledProviders.push("tpb");
    if (document.getElementById("src_eztv")?.checked) enabledProviders.push("eztv");
    if (document.getElementById("src_nyaa")?.checked) enabledProviders.push("nyaa");
    if (document.getElementById("src_kkphim")?.checked) enabledProviders.push("kkphim");
    if (document.getElementById("src_hh3d")?.checked) enabledProviders.push("hh3d");
    const enableKkphimCatalog = document.getElementById("enableKkphimCatalog")?.checked ?? true;
    const enableHh3dCatalog = document.getElementById("enableHh3dCatalog")?.checked ?? true;

    // Tên miền của từng nguồn
    const ytsDomains = document.getElementById("ytsDomains")?.value.trim() || "";
    const tpbDomains = document.getElementById("tpbDomains")?.value.trim() || "";
    const eztvDomains = document.getElementById("eztvDomains")?.value.trim() || "";
    const nyaaDomains = document.getElementById("nyaaDomains")?.value.trim() || "";
    const kkphimDomains = document.getElementById("kkphimDomains")?.value.trim() || "https://phimapi.com";
    const hh3dDomains = document.getElementById("hh3dDomains")?.value.trim() || "https://hoathinh3d.ee, https://hoathinh3d.cv, https://hoathinh3d.in";

    // Nguồn tùy chỉnh được sắp xếp thành các Card cố định trong Lưới
    const customSources = [];
    const customCards = document.querySelectorAll(".custom-source-box");
    customCards.forEach(card => {
        const id = card.dataset.id || `custom_${Date.now()}_${Math.random().toString(36).substr(2, 4)}`;
        const name = card.querySelector(".source-title")?.innerText.trim() || "Nguồn riêng";
        const type = card.dataset.type || "torznab";
        const icon = card.dataset.icon || "🌐";
        const url = card.querySelector(".custom-domain-input")?.value.trim() || "";
        const enabled = card.querySelector(".src-custom-toggle")?.checked ?? true;

        if (url) {
            customSources.push({ id, name, type, icon, url, enabled });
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
        ytsDomains,
        tpbDomains,
        eztvDomains,
        nyaaDomains,
        kkphimDomains,
        hh3dDomains,
        enableKkphimCatalog,
        enableHh3dCatalog,
        customSources
    };
}

// Cập nhật Manifest URL
function updateManifestUrl() {
    const config = getConfiguration();
    const configStr = JSON.stringify(config);
    const encoded = base64UrlEncode(configStr);

    const origin = window.location.origin;
    const host = window.location.host;

    const manifestHttp = `${origin}/${encoded}/manifest.json`;
    const manifestStremio = `stremio://${host}/${encoded}/manifest.json`;

    const inputElem = document.getElementById("manifestUrl");
    const installElem = document.getElementById("installBtn");

    if (inputElem) inputElem.value = manifestHttp;
    if (installElem) installElem.href = manifestStremio;
}

// Hàm Test kết nối Domain trực tiếp
async function testDomainInput(inputId, statusId) {
    const inputElem = document.getElementById(inputId);
    const statusElem = document.getElementById(statusId);
    if (!inputElem || !statusElem) return;

    const text = inputElem.value.trim();
    if (!text) {
        statusElem.className = "test-result error";
        statusElem.innerText = "✕ Vui lòng nhập ít nhất một URL";
        return;
    }

    statusElem.className = "test-result loading";
    statusElem.innerText = `⏳ Đang kiểm tra các tên miền...`;

    try {
        const res = await fetch(`/api/test-connection?url=${encodeURIComponent(text)}`);
        const data = await res.json();

        if (data.status === "ok") {
            statusElem.className = "test-result ok";
            const detailStr = (data.details || []).join(" • ");
            statusElem.innerHTML = `✓ <strong>${data.message}</strong><br><small style="color:#94a3b8">${detailStr}</small>`;
        } else {
            statusElem.className = "test-result error";
            const detailStr = (data.details || []).join(" • ");
            statusElem.innerHTML = `✕ <strong>${data.message}</strong><br><small style="color:#f87171">${detailStr}</small>`;
        }
    } catch (err) {
        statusElem.className = "test-result error";
        statusElem.innerText = `✕ Lỗi khi kiểm tra kết nối: ${err.message}`;
    }
}

// Hàm Test kết nối cho thẻ Custom Source trong Lưới
async function testCustomCardUrl(url, statusElem) {
    if (!url) {
        statusElem.className = "test-result error";
        statusElem.innerText = "✕ Vui lòng nhập URL trước khi kiểm tra";
        return;
    }

    statusElem.className = "test-result loading";
    statusElem.innerText = "⏳ Đang kiểm tra kết nối...";

    try {
        const cleanUrl = url.replace(/\{.*\}/g, "test");
        const res = await fetch(`/api/test-connection?url=${encodeURIComponent(cleanUrl)}`);
        const data = await res.json();
        if (data.status === "ok") {
            statusElem.className = "test-result ok";
            statusElem.innerText = `✓ ${data.message}`;
        } else {
            statusElem.className = "test-result error";
            statusElem.innerText = `✕ ${data.message}`;
        }
    } catch (e) {
        statusElem.className = "test-result error";
        statusElem.innerText = "✕ Không thể gửi yêu cầu kiểm tra";
    }
}

// Render Thẻ Nguồn Riêng Cố Định Trong Lưới (sourcesGrid)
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

    // Tự động suy luận icon nếu chưa có
    if (!source.icon) {
        const lowerName = name.toLowerCase();
        if (lowerName.includes("nyaa") || lowerName.includes("sukebei") || lowerName.includes("anime")) {
            icon = "🌸";
        } else if (lowerName.includes("prowlarr") || lowerName.includes("jackett")) {
            icon = "⚡";
        } else if (lowerName.includes("movie") || lowerName.includes("phim")) {
            icon = "🎬";
        }
    }

    // Xác định nhãn hiển thị loại nguồn
    let typeLabel = "Torznab XML";
    let pillClass = "series";
    if (type === "rss") {
        typeLabel = "Torrent RSS";
        pillClass = "anime";
    } else if (type === "json") {
        typeLabel = "JSON API";
        pillClass = "movie";
    } else {
        pillClass = "all";
    }

    const card = document.createElement("div");
    card.className = "source-box custom-source-box";
    card.dataset.id = id;
    card.dataset.type = type;
    card.dataset.icon = icon;

    card.innerHTML = `
        <div class="source-top">
            <div class="source-title-wrap">
                <span class="source-icon">${icon}</span>
                <div>
                    <div class="source-title" contenteditable="true" title="Bấm vào để đổi tên nguồn">${name}</div>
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
                <input type="text" class="custom-domain-input" value="${url}" placeholder="Nhập link API hoặc domain...">
                <button type="button" class="btn-test">⚡ Kiểm tra</button>
            </div>
            <div class="test-result"></div>
        </div>
    `;

    // Gán sự kiện
    const titleElem = card.querySelector(".source-title");
    const toggleElem = card.querySelector(".src-custom-toggle");
    const inputElem = card.querySelector(".custom-domain-input");
    const deleteBtn = card.querySelector(".btn-delete-card");
    const testBtn = card.querySelector(".btn-test");
    const testStatus = card.querySelector(".test-result");

    titleElem.addEventListener("blur", updateManifestUrl);
    toggleElem.addEventListener("change", updateManifestUrl);
    inputElem.addEventListener("input", updateManifestUrl);

    deleteBtn.addEventListener("click", () => {
        if (confirm(`Bạn có chắc muốn xóa nguồn "${titleElem.innerText.trim()}" khỏi lưới không?`)) {
            card.remove();
            updateManifestUrl();
        }
    });

    testBtn.addEventListener("click", () => {
        testCustomCardUrl(inputElem.value.trim(), testStatus);
    });

    // Chèn thẻ mới vào ngay trước nút "+ Thêm nguồn" trong lưới
    if (addNewCard) {
        grid.insertBefore(card, addNewCard);
    } else {
        grid.appendChild(card);
    }

    updateManifestUrl();
}

// Quản lý Modal Thêm Nguồn Mới
function openAddSourceModal(preset = "custom") {
    const modal = document.getElementById("addSourceModal");
    if (!modal) return;

    // Reset fields
    document.getElementById("modalSrcName").value = "";
    document.getElementById("modalSrcUrl").value = "";
    document.getElementById("modalSrcType").value = "torznab";
    document.getElementById("modalSrcIcon").value = "🌐";

    if (preset === "torznab") {
        applyModalPreset("prowlarr");
    }

    modal.classList.add("active");
    setTimeout(() => {
        document.getElementById("modalSrcName").focus();
    }, 100);
}

function closeAddSourceModal() {
    const modal = document.getElementById("addSourceModal");
    if (modal) modal.classList.remove("active");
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

    renderCustomSourceCard({
        name,
        type,
        icon,
        url,
        enabled: true
    });

    closeAddSourceModal();
}

// Hàm sao chép đa tầng, hỗ trợ 100% mọi trình duyệt (cả HTTP và HTTPS)
async function copyToClipboard(text, inputElem) {
    if (!text && inputElem) {
        text = inputElem.value;
    }
    if (!text) return false;

    // 1. Thử dùng Clipboard API nếu hỗ trợ và trong môi trường bảo mật
    if (navigator.clipboard && window.isSecureContext) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (e) {
            console.warn("navigator.clipboard failed, switching to fallback:", e);
        }
    }

    // 2. Thử document.execCommand('copy') qua inputElem sẵn có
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
    } catch (e) {
        console.warn("execCommand on input failed:", e);
    }

    // 3. Fallback bằng phần tử textarea tạm
    try {
        const temp = document.createElement("textarea");
        temp.value = text;
        temp.style.position = "fixed";
        temp.style.left = "-9999px";
        temp.style.top = "-9999px";
        temp.setAttribute("readonly", "");
        document.body.appendChild(temp);
        temp.focus();
        temp.select();
        temp.setSelectionRange(0, 99999);
        const ok = document.execCommand("copy");
        document.body.removeChild(temp);
        if (ok) return true;
    } catch (e) {
        console.error("Textarea copy fallback failed:", e);
    }

    // 4. Nếu trình duyệt chặn mọi quyền truy cập clipboard, bật prompt để người dùng nhấn Ctrl+C
    window.prompt("Trình duyệt không cho phép tự động sao chép. Vui lòng nhấn Ctrl+C để sao chép:", text);
    return true;
}

// Nạp cấu hình đã lưu từ máy chủ khi vừa mở trang
async function loadInitialConfig() {
    try {
        const res = await fetch("/api/get-config");
        if (!res.status_code && res.ok) {
            const cfg = await res.json();
            
            if (cfg.addonName && document.getElementById("addonName")) document.getElementById("addonName").value = cfg.addonName;
            if (cfg.minSeeds && document.getElementById("minSeeds")) document.getElementById("minSeeds").value = cfg.minSeeds;
            if (cfg.maxStreams && document.getElementById("maxStreams")) document.getElementById("maxStreams").value = cfg.maxStreams;
            if (cfg.sortBy && document.getElementById("sortBy")) document.getElementById("sortBy").value = cfg.sortBy;
            if (document.getElementById("excludeCam")) document.getElementById("excludeCam").checked = cfg.excludeCam ?? true;

            // Nguồn tích hợp
            const provs = cfg.enabledProviders || ["yts", "tpb", "eztv", "nyaa", "kkphim"];
            if (document.getElementById("src_yts")) document.getElementById("src_yts").checked = provs.includes("yts");
            if (document.getElementById("src_tpb")) document.getElementById("src_tpb").checked = provs.includes("tpb");
            if (document.getElementById("src_eztv")) document.getElementById("src_eztv").checked = provs.includes("eztv");
            if (document.getElementById("src_nyaa")) document.getElementById("src_nyaa").checked = provs.includes("nyaa");
            if (document.getElementById("src_kkphim")) document.getElementById("src_kkphim").checked = provs.includes("kkphim");
            if (document.getElementById("src_hh3d")) document.getElementById("src_hh3d").checked = provs.includes("hh3d");
            if (document.getElementById("enableKkphimCatalog")) document.getElementById("enableKkphimCatalog").checked = cfg.enableKkphimCatalog ?? true;
            if (document.getElementById("enableHh3dCatalog")) document.getElementById("enableHh3dCatalog").checked = cfg.enableHh3dCatalog ?? true;

            // Mirrors
            if (cfg.ytsDomains && document.getElementById("ytsDomains")) document.getElementById("ytsDomains").value = cfg.ytsDomains;
            if (cfg.tpbDomains && document.getElementById("tpbDomains")) document.getElementById("tpbDomains").value = cfg.tpbDomains;
            if (cfg.eztvDomains && document.getElementById("eztvDomains")) document.getElementById("eztvDomains").value = cfg.eztvDomains;
            if (cfg.nyaaDomains && document.getElementById("nyaaDomains")) document.getElementById("nyaaDomains").value = cfg.nyaaDomains;
            if (cfg.kkphimDomains && document.getElementById("kkphimDomains")) document.getElementById("kkphimDomains").value = cfg.kkphimDomains;
            if (cfg.hh3dDomains && document.getElementById("hh3dDomains")) document.getElementById("hh3dDomains").value = cfg.hh3dDomains;

            // Nguồn tùy chỉnh trong lưới
            document.querySelectorAll(".custom-source-box").forEach(el => el.remove());
            if (Array.isArray(cfg.customSources)) {
                cfg.customSources.forEach(s => {
                    renderCustomSourceCard(s);
                });
            }
        }
    } catch (e) {
        console.log("Không thể nạp config cũ:", e);
    }
    updateManifestUrl();
}

// Khởi chạy khi DOM load xong
document.addEventListener("DOMContentLoaded", () => {
    // Nạp cấu hình từ server trước
    loadInitialConfig();

    // Lắng nghe tất cả input, select, checkbox
    const inputs = document.querySelectorAll("input, select");
    inputs.forEach(input => {
        input.addEventListener("input", updateManifestUrl);
        input.addEventListener("change", updateManifestUrl);
    });

    // Cập nhật link cố định theo host hiện tại
    const fixedInput = document.getElementById("fixedManifestUrl");
    const fixedInstall = document.getElementById("installFixedBtn");
    if (fixedInput) {
        fixedInput.value = `${window.location.origin}/manifest.json`;
    }
    if (fixedInstall) {
        fixedInstall.href = `stremio://${window.location.host}/manifest.json`;
    }

    // Nút Lưu Cấu Hình Vào Máy Chủ với phản hồi trực quan rõ ràng
    const saveBtn = document.getElementById("saveConfigBtn");
    const saveStatus = document.getElementById("saveStatus");
    if (saveBtn) {
        saveBtn.addEventListener("click", async () => {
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
                        saveStatus.innerHTML = `✓ <strong>Đã lưu thành công!</strong> Tên Addon: <em>"${config.addonName}"</em>. Nuvio sẽ áp dụng ngay.`;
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
    }

    // Nút sao chép link cố định (Khuyên dùng)
    const copyFixedBtn = document.getElementById("copyFixedBtn");
    if (copyFixedBtn) {
        copyFixedBtn.addEventListener("click", async () => {
            const input = document.getElementById("fixedManifestUrl");
            const textToCopy = input ? input.value : `${window.location.origin}/manifest.json`;
            const ok = await copyToClipboard(textToCopy, input);
            if (ok) {
                const orig = copyFixedBtn.innerText;
                copyFixedBtn.innerText = "✓ Đã Sao Chép Link!";
                copyFixedBtn.style.backgroundColor = "#10b981";
                copyFixedBtn.style.borderColor = "#10b981";
                setTimeout(() => {
                    copyFixedBtn.innerText = orig;
                    copyFixedBtn.style.backgroundColor = "";
                    copyFixedBtn.style.borderColor = "";
                }, 2500);
            }
        });
    }

    // Nút sao chép link động nâng cao
    const copyBtn = document.getElementById("copyBtn");
    if (copyBtn) {
        copyBtn.addEventListener("click", async () => {
            const manifestInput = document.getElementById("manifestUrl");
            const textToCopy = manifestInput ? manifestInput.value : "";
            if (!textToCopy) return;
            const ok = await copyToClipboard(textToCopy, manifestInput);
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
    }

    // Đóng modal khi click ra ngoài overlay
    const modalOverlay = document.getElementById("addSourceModal");
    if (modalOverlay) {
        modalOverlay.addEventListener("click", (e) => {
            if (e.target === modalOverlay) {
                closeAddSourceModal();
            }
        });
    }
});
