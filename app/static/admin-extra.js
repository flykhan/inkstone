/* ============================================================
   纸上 · 后台「媒体库」与「工具」页脚本（原生 JS，无依赖）
   功能：拖拽上传 + 选中文件预检 + 复制 URL / Markdown + 下载按钮防重复提交
   说明：只被 admin/media.html 与 admin/tools.html 引入，
         不碰 admin.js 里的编辑器/导航逻辑。
   ============================================================ */
(function () {
  "use strict";

  var MEDIA_MAX_FILE = 10 * 1024 * 1024; // 10 MB
  var MEDIA_MAX_BATCH = 20 * 1024 * 1024; // 20 MB
  var MEDIA_MAX_FILES = 20;
  var MEDIA_ACCEPT = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"];

  var formatSize = function (bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / 1024 / 1024).toFixed(2) + " MB";
  };

  var acceptLabel = MEDIA_ACCEPT.map(function (item) {
    return item.slice(1).toUpperCase();
  }).join(" / ");

  /* ---------- 复制到剪贴板（优先 Clipboard API，HTTP 下回退 execCommand） ---------- */

  var legacyCopy = function (text) {
    return new Promise(function (resolve, reject) {
      try {
        var area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "");
        area.setAttribute("aria-hidden", "true");
        area.style.position = "fixed";
        area.style.top = "-9999px";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        area.setSelectionRange(0, area.value.length);
        var ok = document.execCommand("copy");
        document.body.removeChild(area);
        if (ok) resolve();
        else reject(new Error("copy failed"));
      } catch (err) {
        reject(err);
      }
    });
  };

  var copyText = function (text) {
    // Clipboard API 可能因为文档未聚焦、权限被拒而失败，失败时回退到 execCommand
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).catch(function () {
        return legacyCopy(text);
      });
    }
    return legacyCopy(text);
  };

  /* ---------- 轻提示条 ---------- */

  var toast = document.getElementById("media-toast");
  var toastTimer = null;

  var showToast = function (message, kind) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.toggle("is-visible", true);
    toast.hidden = false;
    toast.setAttribute("data-kind", kind || "ok");
    if (toastTimer) window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () {
      toast.classList.remove("is-visible");
      window.setTimeout(function () {
        toast.hidden = true;
      }, 220);
    }, 1900);
  };

  document.addEventListener("click", function (event) {
    var target = event.target;
    if (!target || typeof target.closest !== "function") return;
    var button = target.closest("[data-copy]");
    if (!button) return;
    var text = button.getAttribute("data-copy") || "";
    if (!text) return;
    var label = button.getAttribute("data-copy-label") || "内容";
    var original = button.textContent;

    copyText(text)
      .then(function () {
        button.textContent = "已复制";
        showToast(label + "已复制：" + text, "ok");
        window.setTimeout(function () {
          button.textContent = original;
        }, 1400);
      })
      .catch(function () {
        showToast("复制失败，请手动选中：“" + text + "”", "error");
      });
  });

  /* ---------- 缩略图加载失败：退化成扩展名标签，别留一个裂图 ---------- */

  // image 的 error 事件不冒泡，必须用捕获阶段监听
  document.addEventListener(
    "error",
    function (event) {
      var img = event.target;
      if (!img || img.tagName !== "IMG") return;
      if (!img.closest) return;
      var thumb = img.closest(".media-card__thumb");
      if (!thumb || thumb.getAttribute("data-broken") === "1") return;
      thumb.setAttribute("data-broken", "1");
      var ext = thumb.getAttribute("data-ext") || "FILE";
      img.remove();
      var badge = document.createElement("span");
      badge.className = "media-card__ext";
      badge.textContent = "无法预览 · " + ext;
      thumb.appendChild(badge);
    },
    true
  );

  /* ---------- 媒体库：拖拽 + 预检 + 上传状态 ---------- */

  var form = document.getElementById("media-upload-form");
  if (!form) {
    setupDownloadButtons();
    return;
  }

  var input = document.getElementById("media-files");
  var dropZone = document.getElementById("media-drop");
  var submit = document.getElementById("media-upload-submit");
  var status = document.getElementById("media-upload-status");
  var bar = document.getElementById("media-upload-bar");

  var files = [];
  var uploading = false;

  var setStatus = function (text, isError) {
    if (!status) return;
    status.textContent = text;
    status.classList.toggle("is-error", !!isError);
  };

  var renderStatus = function () {
    if (uploading) return;
    if (!files.length) {
      setStatus("还没有选择文件。", false);
      return;
    }
    var total = files.reduce(function (sum, file) {
      return sum + file.size;
    }, 0);
    var names = files
      .slice(0, 3)
      .map(function (file) {
        return file.name;
      })
      .join("、");
    var more = files.length > 3 ? " 等 " + files.length + " 个" : "";
    setStatus("已选：" + names + more + "（合计 " + formatSize(total) + "）", false);
  };

  var syncInput = function () {
    // 让 <input name="files"> 与我们的列表保持一致；不支持 DataTransfer 时无能为力，
    // 此时以浏览器原生选择为准（列表仅作提示）。
    try {
      if (typeof window.DataTransfer !== "function" || !input) return;
      var transfer = new window.DataTransfer();
      files.forEach(function (file) {
        transfer.items.add(file);
      });
      input.files = transfer.files;
    } catch (err) {
      /* 只读 input.files 的旧浏览器：忽略，提交时仍以原生选择为准 */
    }
  };

  var validate = function (incoming) {
    var accepted = [];
    var problems = [];
    var total = 0;

    files.forEach(function (file) {
      total += file.size;
    });

    Array.prototype.forEach.call(incoming, function (file) {
      var name = file.name || "";
      var dot = name.lastIndexOf(".");
      var suffix = dot === -1 ? "" : name.slice(dot).toLowerCase();

      if (MEDIA_ACCEPT.indexOf(suffix) === -1) {
        problems.push("「" + name + "」不是支持的格式（" + acceptLabel + "）");
        return;
      }
      if (file.size > MEDIA_MAX_FILE) {
        problems.push("「" + name + "」超过 10 MB（" + formatSize(file.size) + "）");
        return;
      }
      if (!file.size) {
        problems.push("「" + name + "」是空文件");
        return;
      }
      if (files.length + accepted.length >= MEDIA_MAX_FILES) {
        problems.push("一次最多上传 " + MEDIA_MAX_FILES + " 个文件");
        return;
      }
      if (total + file.size > MEDIA_MAX_BATCH) {
        problems.push("单次合计不能超过 20 MB，「" + name + "」已跳过");
        return;
      }
      total += file.size;
      accepted.push(file);
    });

    return { accepted: accepted, problems: problems };
  };

  var addFiles = function (incoming) {
    if (uploading) return;
    if (!incoming || !incoming.length) return;
    var result = validate(incoming);
    result.accepted.forEach(function (file) {
      // 同名同大小视为重复选择，忽略
      var duplicate = files.some(function (item) {
        return item.name === file.name && item.size === file.size;
      });
      if (!duplicate) files.push(file);
    });
    syncInput();
    renderStatus();
    if (result.problems.length) {
      setStatus(result.problems.slice(0, 3).join("；"), true);
      if (result.problems.length > 3) {
        showToast("还有 " + (result.problems.length - 3) + " 个文件被跳过", "error");
      }
    }
  };

  if (input) {
    input.addEventListener("change", function () {
      if (uploading) return;
      var picked = input.files;
      if (!picked || !picked.length) return;
      // 先清空列表，避免「预检失败的文件」残留在提示里
      files = [];
      addFiles(picked);
    });
  }

  if (dropZone) {
    var dragDepth = 0;
    var hasFiles = function (event) {
      var transfer = event.dataTransfer;
      if (!transfer || !transfer.types) return false;
      return Array.prototype.indexOf.call(transfer.types, "Files") !== -1;
    };
    var setDragState = function (active) {
      dropZone.classList.toggle("is-dragover", active);
    };

    dropZone.addEventListener("dragenter", function (event) {
      if (!hasFiles(event) || uploading) return;
      event.preventDefault();
      dragDepth += 1;
      setDragState(true);
    });

    dropZone.addEventListener("dragover", function (event) {
      if (!hasFiles(event) || uploading) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
    });

    dropZone.addEventListener("dragleave", function () {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) setDragState(false);
    });

    dropZone.addEventListener("drop", function (event) {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepth = 0;
      setDragState(false);
      if (uploading) return;
      var transfer = event.dataTransfer;
      var dropped = transfer ? transfer.files : null;
      if (!dropped || !dropped.length) return;
      files = [];
      addFiles(dropped);
    });
  }

  // 文件被拖到页面空白处时，别让浏览器直接打开它
  document.addEventListener("dragover", function (event) {
    if (!event.dataTransfer || !event.dataTransfer.types) return;
    if (Array.prototype.indexOf.call(event.dataTransfer.types, "Files") === -1) return;
    if (dropZone && dropZone.contains(event.target)) return;
    event.preventDefault();
  });

  document.addEventListener("drop", function (event) {
    if (!event.dataTransfer || !event.dataTransfer.types) return;
    if (Array.prototype.indexOf.call(event.dataTransfer.types, "Files") === -1) return;
    if (dropZone && dropZone.contains(event.target)) return;
    event.preventDefault();
  });

  form.addEventListener("submit", function (event) {
    if (uploading) {
      event.preventDefault();
      return;
    }
    if (!files.length) {
      // 没经过 change/drop（例如浏览器不支持 DataTransfer 回写）时，退回原生选择
      var native = input && input.files ? input.files : null;
      if (!native || !native.length) {
        event.preventDefault();
        setStatus("请先选择要上传的文件。", true);
        if (input) input.focus();
        return;
      }
    }

    uploading = true;
    form.setAttribute("aria-busy", "true");
    if (bar) bar.hidden = false;
    if (submit) {
      submit.disabled = true;
      submit.textContent = "正在上传…";
    }
    setStatus("正在上传 " + files.length + " 个文件，请稍候…", false);
  });

  // 从往返缓存（bfcache）返回时恢复按钮，避免「正在上传」卡住
  window.addEventListener("pageshow", function () {
    uploading = false;
    form.removeAttribute("aria-busy");
    if (bar) bar.hidden = true;
    if (submit) {
      submit.disabled = false;
      submit.textContent = "上传";
    }
    renderStatus();
  });

  renderStatus();
  setupDownloadButtons();

  /* ---------- 工具页：下载按钮防重复提交 ---------- */

  function setupDownloadButtons() {
    var forms = document.querySelectorAll(".tools-form");
    Array.prototype.forEach.call(forms, function (toolForm) {
      var button = toolForm.querySelector("button[type='submit']");
      if (!button) return;
      var original = button.textContent;
      var busyLabel = original.indexOf("备份") !== -1 ? "正在打包数据库…" : "正在打包文章…";

      toolForm.addEventListener("submit", function () {
        button.disabled = true;
        button.textContent = busyLabel;
      });

      window.addEventListener("pageshow", function () {
        button.disabled = false;
        button.textContent = original;
      });
    });
  }
})();
