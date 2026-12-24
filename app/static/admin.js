/* ============================================================
   砚边 · 管理后台脚本（原生 JS，无依赖）
   功能：主题切换、正文字体切换、移动端导航折叠、删除二次确认、
         Markdown 实时预览、字数统计、Ctrl/⌘+S 保存、
         Markdown 导入（拖拽 / 文件列表 / 大小校验 / 防重复提交）
   说明：主题防闪烁内联脚本已在各页面 <head> 中先行执行，
         这里只负责按钮状态与后续切换。
   ============================================================ */
(function () {
  "use strict";

  const SKIN_KEY = "skin";
  const THEME_KEY = "theme";
  const LINENOS_KEY = "linenos";
  const FONT_KEY = "fontfamily";
  const SKINS = ["ink", "nes", "island", "bubbletea"];
  // 正文字体六档：与 app.js 的 FONT_VALUES、templating.py 的 _FONT_CHOICES、
  // routes_admin.py 的 _FONT_FAMILY_CHOICES 四处一致。
  const FONT_VALUES = ["auto", "serif", "sans", "rounded", "mono", "pixel"];
  const THEME_COLORS = {
    ink: { light: "#fbf9f5", dark: "#131210" },
    nes: { light: "#f2efe4", dark: "#14161c" },
    island: { light: "#f8f8f0", dark: "#241f1a" },
    bubbletea: { light: "#f7f6fb", dark: "#201f26" },
  };
  const root = document.documentElement;
  const EMPTY_PREVIEW = '<p class="editor-preview__empty">开始输入 Markdown，这里会实时渲染预览。</p>';

  /* ---------- 主题切换 ---------- */
  const readStoredSkin = () => {
    try {
      const value = window.localStorage.getItem(SKIN_KEY);
      return SKINS.includes(value) ? value : null;
    } catch (err) {
      return null;
    }
  };

  const readStoredTheme = () => {
    try {
      const value = window.localStorage.getItem(THEME_KEY);
      return value === "dark" || value === "light" ? value : null;
    } catch (err) {
      return null;
    }
  };

  // 代码行号的本地偏好：只认 "on" / "off"，其余当作「没选过」回落到站点默认。
  const readStoredLineNumbers = () => {
    try {
      const value = window.localStorage.getItem(LINENOS_KEY);
      return value === "on" || value === "off" ? value : null;
    } catch (err) {
      return null;
    }
  };

  // 正文字体的本地偏好：只认六档里的值，其余（手改 storage、老版本留下的
  // 脏值）一律当作「没选过」，回落到站点默认。
  const readStoredFontFamily = () => {
    try {
      const value = window.localStorage.getItem(FONT_KEY);
      return FONT_VALUES.includes(value) ? value : null;
    } catch (err) {
      return null;
    }
  };

  const defaultSkin = () => {
    const value = root.getAttribute("data-default-skin");
    return SKINS.includes(value) ? value : "ink";
  };

  // 站点默认行号：服务端写在 <html> 的 data-default-line-numbers（"1" / "0"）。
  // 与 app.js、_theme_init.html 用的是同一套解释：只有 "1" 才是显示。
  const defaultLineNumbers = () =>
    root.getAttribute("data-default-line-numbers") === "1" ? "on" : "off";

  // 站点默认字体：_theme_init.html 在改写 data-font 之前会先把服务端原值
  // 镜像到 data-default-font，这里读镜像而不是读当前属性 ——
  // 否则访客在别的标签页改过字体后，后台会把这个覆盖值当成「站点默认」。
  const defaultFontFamily = () => {
    const mirrored = root.getAttribute("data-default-font");
    if (FONT_VALUES.includes(mirrored)) return mirrored;
    const current = root.getAttribute("data-font");
    return FONT_VALUES.includes(current) ? current : "auto";
  };

  const systemTheme = () =>
    window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";

  const currentSkin = () => {
    const value = root.getAttribute("data-skin");
    return SKINS.includes(value) ? value : "ink";
  };

  const currentLineNumbers = () =>
    root.getAttribute("data-line-numbers") === "on" ? "on" : "off";

  // 按钮状态一律从 <html> 属性读，不从 localStorage 读 ——
  // 属性是唯一真源，按钮只是它的镜像，否则会出现「按钮显示按下、页面却没变」。
  const currentFontFamily = () => {
    const value = root.getAttribute("data-font");
    return FONT_VALUES.includes(value) ? value : "auto";
  };

  const persistValue = (key, value) => {
    try {
      window.localStorage.setItem(key, value);
    } catch (err) {
      /* 隐私模式下写入失败，忽略即可 */
    }
  };

  const removeStored = (key) => {
    try {
      window.localStorage.removeItem(key);
    } catch (err) {
      /* 隐私模式下删除失败，忽略即可 */
    }
  };

  const syncThemeColor = () => {
    const meta = document.querySelector('meta[name="theme-color"]');
    if (!meta) return;
    const colors = THEME_COLORS[currentSkin()] || THEME_COLORS.ink;
    meta.setAttribute("content", colors[root.getAttribute("data-theme") === "dark" ? "dark" : "light"]);
  };

  const syncAppearance = () => {
    const skin = currentSkin();
    const themeMode = readStoredTheme() || "system";
    const lineNumbers = currentLineNumbers();
    document.querySelectorAll(".js-skin-option").forEach((button) => {
      button.setAttribute(
        "aria-pressed",
        button.getAttribute("data-skin-value") === skin ? "true" : "false"
      );
    });
    document.querySelectorAll(".js-theme-option").forEach((button) => {
      button.setAttribute(
        "aria-pressed",
        button.getAttribute("data-theme-value") === themeMode ? "true" : "false"
      );
    });
    document.querySelectorAll(".js-linenos-option").forEach((button) => {
      button.setAttribute(
        "aria-pressed",
        button.getAttribute("data-linenos-value") === lineNumbers ? "true" : "false"
      );
    });
    document.querySelectorAll(".js-font-option").forEach((button) => {
      button.setAttribute(
        "aria-pressed",
        button.getAttribute("data-font-value") === currentFontFamily() ? "true" : "false"
      );
    });
  };

  /* 这里原来有个 closeAppearance()，每点一个选项就把它所在的那层
     <details class="appearance"> 关掉。已经删掉，理由与前台 app.js 里那段
     一模一样：用户改完皮肤还想接着挑配色、再看看字体，每点一次就收起来
     等于把「连续调」切成「点一次 → 重新打开 → 再点一次」。后台侧栏只有
     「外观」一个菜单，被这个行为打断的频次反而更高，所以一并改掉。
     收起只留给三种明确意图：① 点面板外面（下面 document 的 click 监听）；
     ② 按 Esc（每个 menu 自己的 keydown）；③ 再点一次触发器 <summary>
     （<details> 原生行为，这里不拦）。 */

  const applySkin = (skin, options = {}) => {
    const next = SKINS.includes(skin) ? skin : "ink";
    root.setAttribute("data-skin", next);
    if (options.persist) {
      persistValue(SKIN_KEY, next);
    }
    syncThemeColor();
    syncAppearance();
  };

  const applyTheme = (theme, options = {}) => {
    const next = theme === "dark" ? "dark" : "light";
    root.setAttribute("data-theme", next);
    root.style.colorScheme = next;
    if (options.persist) {
      persistValue(THEME_KEY, next);
    } else if (options.clearStored) {
      removeStored(THEME_KEY);
    }
    syncThemeColor();
    syncAppearance();
  };

  // 行号开关：属性是唯一真源，localStorage 只记住访客的选择。
  // 后台页面没有 .prose 代码块（Markdown 预览用的是 .preview-prose），
  // 所以「按行拆分」只在 app.js 里做；这里负责按钮状态与持久化，
  // 让后台和前台的 localStorage / 属性保持一致。
  const applyLineNumbers = (value, options = {}) => {
    const next = value === "on" ? "on" : "off";
    root.setAttribute("data-line-numbers", next);
    if (options.persist) {
      persistValue(LINENOS_KEY, next);
    }
    syncAppearance();
  };

  // 正文字体：属性是唯一真源（style.css 的六条 html[data-font=...] 只认属性），
  // localStorage 只记住这个浏览器的选择。后台侧栏与登录页也渲染「外观」菜单，
  // 所以这两个页面必须和前台 app.js 保持同一套行为 —— 否则后台那排字体按钮
  // 会是死的（点了没反应），而它们和能用的皮肤 / 配色按钮并排摆在一起。
  const applyFontFamily = (value, options = {}) => {
    const next = FONT_VALUES.includes(value) ? value : "auto";
    root.setAttribute("data-font", next);
    if (options.persist) {
      persistValue(FONT_KEY, next);
    }
    syncAppearance();
  };

  applySkin(readStoredSkin() || defaultSkin(), { persist: false });
  applyTheme(readStoredTheme() || systemTheme(), { persist: false });
  applyLineNumbers(readStoredLineNumbers() || defaultLineNumbers(), { persist: false });
  // 启动那次 persist 必须是 false：把读出来的值写回去，后台改站点默认就永远不生效。
  applyFontFamily(readStoredFontFamily() || defaultFontFamily(), { persist: false });

  document.querySelectorAll(".js-skin-option").forEach((button) => {
    button.addEventListener("click", () => {
      applySkin(button.getAttribute("data-skin-value"), { persist: true });
    });
  });

  document.querySelectorAll(".js-theme-option").forEach((button) => {
    button.addEventListener("click", () => {
      const value = button.getAttribute("data-theme-value");
      if (value === "system") {
        applyTheme(systemTheme(), { clearStored: true });
      } else {
        applyTheme(value, { persist: true });
      }
    });
  });

  document.querySelectorAll(".js-linenos-option").forEach((button) => {
    button.addEventListener("click", () => {
      applyLineNumbers(button.getAttribute("data-linenos-value"), { persist: true });
    });
  });

  document.querySelectorAll(".js-font-option").forEach((button) => {
    button.addEventListener("click", () => {
      applyFontFamily(button.getAttribute("data-font-value"), { persist: true });
    });
  });

  const appearanceMenus = Array.from(document.querySelectorAll("details.appearance"));
  appearanceMenus.forEach((menu) => {
    const summary = menu.querySelector("summary");
    menu.addEventListener("toggle", () => {
      if (!menu.open) return;
      appearanceMenus.forEach((other) => {
        if (other !== menu) other.open = false;
      });
    });
    menu.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        menu.open = false;
        if (summary) summary.focus();
      }
    });
  });

  // 「点外面收起」是面板唯一还留着的点击关闭路径（选项自己不再关面板了，
  // 见上面那段说明）。判断必须用 menu.contains() —— 只要点中的元素还在
  // <details> 里（面板空白处、组标题、提示文字都算），就不关。
  // <summary> 自己也在 menu 里，所以点触发器不会被这里抢掉，交给 <details>
  // 的原生 toggle 处理。
  document.addEventListener("click", (event) => {
    appearanceMenus.forEach((menu) => {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
  });

  const systemMedia = window.matchMedia
    ? window.matchMedia("(prefers-color-scheme: dark)")
    : null;
  if (systemMedia) {
    const onSystemThemeChange = (event) => {
      // 用户手动选择过主题时，不再跟随系统
      if (readStoredTheme()) return;
      applyTheme(event.matches ? "dark" : "light", { persist: false });
    };
    if (typeof systemMedia.addEventListener === "function") {
      systemMedia.addEventListener("change", onSystemThemeChange);
    } else if (typeof systemMedia.addListener === "function") {
      systemMedia.addListener(onSystemThemeChange);
    }
  }

  window.addEventListener("storage", (event) => {
    if (event.key === SKIN_KEY) {
      applySkin(readStoredSkin() || defaultSkin(), { persist: false });
    } else if (event.key === THEME_KEY) {
      applyTheme(readStoredTheme() || systemTheme(), { persist: false });
    } else if (event.key === LINENOS_KEY) {
      applyLineNumbers(readStoredLineNumbers() || defaultLineNumbers(), { persist: false });
    } else if (event.key === FONT_KEY) {
      applyFontFamily(readStoredFontFamily() || defaultFontFamily(), { persist: false });
    }
  });

  /* ---------- 移动端导航折叠 ---------- */
  const navToggle = document.getElementById("admin-nav-toggle");
  const nav = document.getElementById("admin-nav");
  const navClose = document.getElementById("admin-nav-close");
  const mobileQuery = window.matchMedia
    ? window.matchMedia("(max-width: 860px)")
    : null;

  const setNavOpen = (open) => {
    if (!nav || !navToggle) return;
    nav.classList.toggle("is-open", open);
    navToggle.setAttribute("aria-expanded", open ? "true" : "false");
    navToggle.setAttribute("aria-label", open ? "收起导航" : "展开导航");
    document.body.classList.toggle("admin-nav-open", open);
  };

  if (nav && navToggle) {
    navToggle.addEventListener("click", () => {
      setNavOpen(!nav.classList.contains("is-open"));
    });

    if (navClose) {
      navClose.addEventListener("click", () => setNavOpen(false));
    }

    // 点击导航项后收起面板
    nav.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => setNavOpen(false));
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") setNavOpen(false);
    });

    document.addEventListener("click", (event) => {
      if (!nav.classList.contains("is-open")) return;
      if (nav.contains(event.target) || navToggle.contains(event.target)) return;
      setNavOpen(false);
    });

    if (mobileQuery) {
      const onViewportChange = (event) => {
        if (!event.matches) setNavOpen(false);
      };
      if (typeof mobileQuery.addEventListener === "function") {
        mobileQuery.addEventListener("change", onViewportChange);
      } else if (typeof mobileQuery.addListener === "function") {
        mobileQuery.addListener(onViewportChange);
      }
    }
  }

  /* ---------- 删除等危险操作二次确认（data-confirm） ---------- */
  document.addEventListener(
    "submit",
    (event) => {
      const form = event.target;
      if (!form || typeof form.getAttribute !== "function") return;

      const submitter = event.submitter || document.activeElement;
      let message = "";
      if (submitter && typeof submitter.getAttribute === "function") {
        message = submitter.getAttribute("data-confirm") || "";
      }
      if (!message) message = form.getAttribute("data-confirm") || "";
      if (!message) return;

      if (!window.confirm(message)) {
        event.preventDefault();
        event.stopPropagation();
      }
    },
    true
  );

  /* ---------- 编辑器：实时预览 / 字数统计 / Ctrl+S ---------- */
  const textarea = document.getElementById("content-md");
  const preview = document.getElementById("preview");
  const previewError = document.getElementById("preview-error");
  const previewState = document.getElementById("preview-state");
  const wordCounters = document.querySelectorAll("[data-word-count]");

  const showPreviewError = (message) => {
    if (previewError) {
      previewError.textContent = message;
      previewError.hidden = false;
    }
    if (previewState) previewState.textContent = "预览失败";
  };

  const hidePreviewError = () => {
    if (previewError) {
      previewError.hidden = true;
      previewError.textContent = "";
    }
    if (previewState) previewState.textContent = "实时更新";
  };

  const updateWordCount = () => {
    if (!textarea || wordCounters.length === 0) return;
    const text = textarea.value || "";
    const chars = text.replace(/\s+/g, "").length;
    const minutes = chars === 0 ? 0 : Math.max(1, Math.ceil(chars / 300));
    const label =
      chars === 0
        ? "0 字"
        : chars.toLocaleString("zh-CN") + " 字 · 约 " + minutes + " 分钟";
    wordCounters.forEach((element) => {
      element.textContent = label;
    });
  };

  let previewTimer = null;
  let inflight = null;
  let latestRequest = 0;

  const requestPreview = (content) => {
    if (!preview) return;

    const requestId = latestRequest + 1;
    latestRequest = requestId;

    if (inflight && typeof inflight.abort === "function") {
      inflight.abort();
    }

    let controller = null;
    if (typeof window.AbortController === "function") {
      controller = new window.AbortController();
      inflight = controller;
    }

    const body = new FormData();
    body.append("content_md", content);

    const options = {
      method: "POST",
      body: body,
      credentials: "same-origin",
      headers: { Accept: "application/json" }
    };
    if (controller) options.signal = controller.signal;

    if (previewState) previewState.textContent = "正在更新…";

    window
      .fetch("/admin/preview", options)
      .then((response) => {
        if (!response.ok) throw new Error("服务器返回 " + response.status);
        return response.json();
      })
      .then((data) => {
        if (requestId !== latestRequest) return;
        if (!data || typeof data.html !== "string") {
          throw new Error("响应格式不正确");
        }
        preview.innerHTML = data.html || EMPTY_PREVIEW;
        hidePreviewError();
      })
      .catch((err) => {
        if (requestId !== latestRequest) return;
        if (err && err.name === "AbortError") return;
        const detail = err && err.message ? "（" + err.message + "）" : "";
        showPreviewError("预览更新失败，请检查网络后重试。" + detail);
      })
      .then(() => {
        if (controller && inflight === controller) inflight = null;
      });
  };

  const refreshEditor = () => {
    updateWordCount();
    if (!textarea || !preview) return;

    if (previewTimer) window.clearTimeout(previewTimer);
    previewTimer = window.setTimeout(() => {
      const content = textarea.value || "";
      if (!content.trim()) {
        preview.innerHTML = EMPTY_PREVIEW;
        hidePreviewError();
        return;
      }
      requestPreview(content);
    }, 300);
  };

  if (textarea && preview) {
    textarea.addEventListener("input", refreshEditor);
    updateWordCount();
    const initial = textarea.value || "";
    if (initial.trim()) requestPreview(initial);
  }

  /* ---------- 编辑器：预览面板开关（窄屏） ---------- */
  const previewToggle = document.getElementById("preview-toggle");
  const previewPane = document.getElementById("preview-pane");
  const previewClose = document.getElementById("preview-close");
  const widePreviewQuery = window.matchMedia
    ? window.matchMedia("(min-width: 1081px)")
    : null;

  const setPreviewOpen = (open) => {
    if (!previewToggle || !previewPane) return;
    const narrow = !(widePreviewQuery && widePreviewQuery.matches);
    previewPane.classList.toggle("is-open", open);
    document.body.classList.toggle("editor-preview-open", open && narrow);
    previewToggle.setAttribute("aria-expanded", open ? "true" : "false");
    previewToggle.textContent = open ? "收起预览" : "预览";
  };

  if (previewToggle && previewPane) {
    // 宽屏时预览常驻；窄屏默认收起，由按钮切换
    const syncPreviewMode = () => {
      setPreviewOpen(widePreviewQuery ? widePreviewQuery.matches : true);
    };
    previewToggle.addEventListener("click", () => {
      const open = !previewPane.classList.contains("is-open");
      setPreviewOpen(open);
      if (open && previewClose && widePreviewQuery && !widePreviewQuery.matches) {
        previewClose.focus();
      }
    });
    if (previewClose) {
      previewClose.addEventListener("click", () => {
        setPreviewOpen(false);
        previewToggle.focus();
      });
    }
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (!previewPane.classList.contains("is-open")) return;
      if (widePreviewQuery && widePreviewQuery.matches) return;
      setPreviewOpen(false);
      previewToggle.focus();
    });
    if (widePreviewQuery) {
      if (typeof widePreviewQuery.addEventListener === "function") {
        widePreviewQuery.addEventListener("change", syncPreviewMode);
      } else if (typeof widePreviewQuery.addListener === "function") {
        widePreviewQuery.addListener(syncPreviewMode);
      }
    }
    syncPreviewMode();
  }

  /* ---------- 编辑器：Markdown 语法帮助抽屉 ---------- */
  const helpDialog = document.getElementById("md-help");
  const helpTrigger = document.getElementById("md-help-open");
  const helpClose = helpDialog ? helpDialog.querySelector("[data-mdhelp-close]") : null;
  const helpSearch = document.getElementById("md-help-search");
  const helpCount = document.getElementById("md-help-count");
  const helpEmpty = document.getElementById("md-help-empty");
  const helpStatus = document.getElementById("md-help-status");
  const helpGroups = helpDialog
    ? Array.prototype.slice.call(helpDialog.querySelectorAll("[data-mdhelp-group]"))
    : [];
  const helpItems = helpDialog
    ? Array.prototype.slice.call(helpDialog.querySelectorAll("[data-mdhelp-item]"))
    : [];

  const HELP_COPY_ICON =
    '<svg class="mdhelp__copy-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"' +
    ' stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"' +
    ' focusable="false"><rect x="9" y="9" width="11" height="11" rx="2"/>' +
    '<path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg>';
  const HELP_DONE_ICON =
    '<svg class="mdhelp__copy-done" viewBox="0 0 24 24" fill="none" stroke="currentColor"' +
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"' +
    ' focusable="false"><path d="M5 12.5 10 17.5 19 7"/></svg>';

  // 复制文本：优先 Clipboard API，非安全上下文回退到 execCommand
  const copyHelpText = (text) => {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise((resolve, reject) => {
      try {
        const area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "");
        area.setAttribute("aria-hidden", "true");
        area.style.position = "fixed";
        area.style.top = "-9999px";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        area.setSelectionRange(0, area.value.length);
        const ok = document.execCommand("copy");
        document.body.removeChild(area);
        if (ok) resolve();
        else reject(new Error("copy failed"));
      } catch (err) {
        reject(err);
      }
    });
  };

  const normalizeQuery = (value) =>
    (value || "").toLowerCase().replace(/[\s\u3000]+/g, " ").trim();

  const filterHelp = () => {
    if (helpGroups.length === 0) return;
    const query = normalizeQuery(helpSearch ? helpSearch.value : "");
    const tokens = query ? query.split(" ") : [];
    let visible = 0;

    helpGroups.forEach((group) => {
      const titleNode = group.querySelector(".mdhelp__group-title");
      const title = normalizeQuery(titleNode ? titleNode.textContent : "");
      // 关键词命中分组名时，整组都留下（搜「数学」比只留一条更顺手）
      const groupMatches =
        tokens.length > 0 && tokens.every((token) => title.indexOf(token) !== -1);
      let shown = 0;

      group.querySelectorAll("[data-mdhelp-item]").forEach((item) => {
        const haystack = normalizeQuery(
          (item.getAttribute("data-keywords") || "") + " " + item.textContent
        );
        const matched =
          tokens.length === 0 ||
          groupMatches ||
          tokens.every((token) => haystack.indexOf(token) !== -1);
        item.hidden = !matched;
        if (matched) shown += 1;
      });

      group.hidden = shown === 0;
      visible += shown;
    });

    if (helpCount) {
      helpCount.textContent = tokens.length
        ? "找到 " + visible + " 条"
        : "共 " + helpItems.length + " 条语法";
    }
    if (helpEmpty) helpEmpty.hidden = visible !== 0;
  };

  if (helpDialog) {
    let helpReturnFocus = null;
    const supportsModal = typeof helpDialog.showModal === "function";
    // 老浏览器里 <dialog> 是未知元素，没有 .open 属性，用属性判断兜底
    const helpIsOpen = () =>
      supportsModal ? helpDialog.open : helpDialog.hasAttribute("open");

    const openHelp = () => {
      if (helpIsOpen()) return;
      helpReturnFocus = document.activeElement;
      if (helpSearch) helpSearch.value = "";
      filterHelp();
      if (supportsModal) {
        helpDialog.showModal();
      } else {
        helpDialog.setAttribute("open", "");
      }
      document.body.classList.add("mdhelp-open");
      if (helpSearch) helpSearch.focus();
    };

    const closeHelp = () => {
      if (!helpIsOpen()) return;
      if (typeof helpDialog.close === "function") {
        helpDialog.close();
      } else {
        helpDialog.removeAttribute("open");
        restoreHelpFocus();
      }
    };

    const restoreHelpFocus = () => {
      document.body.classList.remove("mdhelp-open");
      const target =
        helpReturnFocus && document.contains(helpReturnFocus) ? helpReturnFocus : helpTrigger;
      helpReturnFocus = null;
      if (target && typeof target.focus === "function") target.focus();
    };

    if (supportsModal) {
      helpDialog.addEventListener("close", restoreHelpFocus);
    } else {
      // 老浏览器没有 showModal：自己处理 Esc 与焦点归还
      helpDialog.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closeHelp();
      });
    }

    if (helpTrigger) helpTrigger.addEventListener("click", openHelp);
    if (helpClose) helpClose.addEventListener("click", closeHelp);
    if (helpSearch) helpSearch.addEventListener("input", filterHelp);

    // 点遮罩（dialog 自身留白区）关闭
    helpDialog.addEventListener("click", (event) => {
      if (event.target === helpDialog) closeHelp();
    });

    // 给每条语法挂复制按钮（模板里不重复写 38 个图标）
    Array.prototype.forEach.call(helpDialog.querySelectorAll(".mdhelp__code"), (box) => {
      if (box.querySelector("[data-mdhelp-copy]")) return;
      const code = box.querySelector("code");
      if (!code) return;
      const item = box.closest("[data-mdhelp-item]");
      const firstKeyword = item
        ? (item.getAttribute("data-keywords") || "").split(" ")[0]
        : "";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "mdhelp__copy";
      button.setAttribute("data-mdhelp-copy", "");
      button.title = "复制语法";
      button.setAttribute(
        "aria-label",
        firstKeyword ? "复制「" + firstKeyword + "」的语法" : "复制这段语法"
      );
      button.innerHTML = HELP_COPY_ICON + HELP_DONE_ICON;
      box.appendChild(button);
    });

    helpDialog.addEventListener("click", (event) => {
      const target = event.target;
      if (!target || typeof target.closest !== "function") return;
      const button = target.closest("[data-mdhelp-copy]");
      if (!button) return;
      const box = button.closest(".mdhelp__code");
      const code = box ? box.querySelector("code") : null;
      if (!code) return;
      const text = code.textContent;
      copyHelpText(text)
        .then(() => {
          button.classList.add("is-copied");
          button.title = "已复制";
          if (helpStatus) helpStatus.textContent = "已复制：" + text.split("\n")[0];
          window.clearTimeout(button._mdhelpTimer);
          button._mdhelpTimer = window.setTimeout(() => {
            button.classList.remove("is-copied");
            button.title = "复制语法";
            if (helpStatus) helpStatus.textContent = "";
          }, 1500);
        })
        .catch(() => {
          if (helpStatus) helpStatus.textContent = "复制失败，请手动选中代码。";
        });
    });

    // Ctrl/⌘ + / 开合面板（与 Ctrl+S 互不干扰，后者在别处单独处理）
    document.addEventListener("keydown", (event) => {
      if (event.defaultPrevented || event.altKey) return;
      if (!(event.metaKey || event.ctrlKey)) return;
      if (event.key !== "/" && event.code !== "Slash") return;
      event.preventDefault();
      if (helpIsOpen()) closeHelp();
      else openHelp();
    });

    filterHelp();
  }

  /* ---------- 编辑器：状态胶囊与未保存提示 ---------- */
  const statusSelect = document.getElementById("post-status");
  const statusPill = document.getElementById("editor-status");
  const dirtyFlag = document.getElementById("editor-dirty");

  if (statusSelect && statusPill) {
    const syncStatus = () => {
      const published = statusSelect.value === "published";
      statusPill.textContent = published ? "已发布" : "草稿";
      statusPill.classList.toggle("status-pill--published", published);
      statusPill.classList.toggle("status-pill--draft", !published);
    };
    statusSelect.addEventListener("change", syncStatus);
  }

  // Ctrl/⌘ + S 保存文章
  document.addEventListener("keydown", (event) => {
    if (!(event.metaKey || event.ctrlKey)) return;
    if (event.key !== "s" && event.key !== "S") return;
    const form = document.getElementById("post-form");
    if (!form) return;
    event.preventDefault();
    if (typeof form.requestSubmit === "function") {
      form.requestSubmit();
    } else {
      form.submit();
    }
  });

  // 防止重复提交（表单校验不通过时不会触发 submit 事件）
  const postForm = document.getElementById("post-form");
  if (postForm) {
    const markDirty = () => {
      if (dirtyFlag) dirtyFlag.hidden = false;
    };
    postForm.addEventListener("input", markDirty);
    postForm.addEventListener("change", markDirty);
    postForm.addEventListener("submit", () => {
      if (dirtyFlag) dirtyFlag.hidden = true;
      const saveButton = document.getElementById("editor-save");
      if (saveButton) {
        saveButton.disabled = true;
        saveButton.textContent = "保存中…";
      }
    });
    window.addEventListener("pageshow", () => {
      const saveButton = document.getElementById("editor-save");
      if (saveButton) {
        saveButton.disabled = false;
        saveButton.textContent = "保存文章";
      }
    });
  }

  /* ---------- Markdown 导入：拖拽 / 文件列表 / 校验 / 防重复提交 ---------- */
  const importForm = document.getElementById("import-form");
  if (importForm) {
    const IMPORT_MAX_FILES = 50;
    const IMPORT_MAX_SIZE = 5 * 1024 * 1024; // 5 MB
    const IMPORT_ACCEPT_RE = /\.(md|markdown|txt)$/i;

    const fileInput = document.getElementById("import-files");
    const dropZone = document.getElementById("import-drop");
    const filesPanel = document.getElementById("import-files-panel");
    const fileList = document.getElementById("import-file-list");
    const filesCount = document.getElementById("import-files-count");
    const clearButton = document.getElementById("import-clear");
    const filesError = document.getElementById("import-files-error");
    const submitButton = document.getElementById("import-submit");
    const submitHint = document.getElementById("import-submit-hint");

    let selectedFiles = [];
    let submitting = false;

    // 能否用 DataTransfer 回写 input.files（用于合并/移除已选文件）
    const canRebuildSelection = (() => {
      try {
        return typeof window.DataTransfer === "function";
      } catch (err) {
        return false;
      }
    })();

    const fileKey = (file) =>
      [file.name, file.size, file.lastModified || 0].join("\u0000");

    const formatSize = (bytes) => {
      if (bytes < 1024) return bytes + " B";
      if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
      return (bytes / 1024 / 1024).toFixed(2) + " MB";
    };

    const setFileError = (messages) => {
      if (!filesError) return;
      const text = (messages || []).join(" ");
      filesError.textContent = text;
      filesError.hidden = !text;
    };

    const syncUi = () => {
      const count = selectedFiles.length;
      const hasFiles = count > 0;
      if (filesCount) filesCount.textContent = String(count);
      if (filesPanel) filesPanel.hidden = !hasFiles;
      if (submitButton) submitButton.disabled = submitting || !hasFiles;
      if (submitHint) {
        if (submitting) {
          submitHint.textContent = "正在解析并写入文章，请稍候…";
        } else if (hasFiles) {
          submitHint.textContent = "已选择 " + count + " 个文件，导入时会逐篇解析。";
        } else {
          submitHint.textContent = "导入时会逐篇解析文件，处理结果会显示在下方。";
        }
      }
    };

    const rebuildSelection = () => {
      if (!canRebuildSelection || !fileInput) return;
      const transfer = new window.DataTransfer();
      selectedFiles.forEach((file) => transfer.items.add(file));
      fileInput.files = transfer.files;
    };

    const renderFileList = () => {
      if (!fileList) return;
      fileList.textContent = "";
      selectedFiles.forEach((file, index) => {
        const item = document.createElement("li");
        item.className = "import-file";

        const info = document.createElement("span");
        info.className = "import-file__info";

        const name = document.createElement("span");
        name.className = "import-file__name";
        name.textContent = file.name;

        const meta = document.createElement("span");
        meta.className = "import-file__meta";
        meta.textContent = formatSize(file.size);

        info.appendChild(name);
        info.appendChild(meta);

        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "import-file__remove";
        remove.setAttribute("aria-label", "移除文件 " + file.name);
        remove.textContent = "移除";
        remove.addEventListener("click", () => {
          selectedFiles.splice(index, 1);
          rebuildSelection();
          renderFileList();
          syncUi();
          setFileError([]);
        });

        item.appendChild(info);
        item.appendChild(remove);
        fileList.appendChild(item);
      });
    };

    const addFiles = (incoming) => {
      const problems = [];
      const seen = new Set(selectedFiles.map(fileKey));
      let limitReported = false;

      Array.from(incoming).forEach((file) => {
        if (!IMPORT_ACCEPT_RE.test(file.name || "")) {
          problems.push("「" + file.name + "」不是支持的格式（仅 .md / .markdown / .txt）。");
          return;
        }
        if (file.size > IMPORT_MAX_SIZE) {
          problems.push("「" + file.name + "」超过 5 MB 上限，已忽略。");
          return;
        }
        const key = fileKey(file);
        if (seen.has(key)) return; // 重复选择同一个文件，忽略
        if (selectedFiles.length >= IMPORT_MAX_FILES) {
          if (!limitReported) {
            problems.push("一次最多导入 " + IMPORT_MAX_FILES + " 个文件，多出的文件已忽略。");
            limitReported = true;
          }
          return;
        }
        seen.add(key);
        selectedFiles.push(file);
      });

      rebuildSelection();
      renderFileList();
      syncUi();
      setFileError(problems);
    };

    if (fileInput) {
      fileInput.addEventListener("change", () => {
        const files = fileInput.files;
        if (!files || !files.length) return;
        // 无法回写 input.files 的旧浏览器：以本次选择为准，避免列表与实际提交不一致
        if (!canRebuildSelection) selectedFiles = [];
        addFiles(files);
      });
    }

    if (clearButton) {
      clearButton.addEventListener("click", () => {
        selectedFiles = [];
        rebuildSelection();
        renderFileList();
        syncUi();
        setFileError([]);
      });
    }

    const eventHasFiles = (event) => {
      const transfer = event.dataTransfer;
      if (!transfer || !transfer.types) return false;
      return Array.prototype.indexOf.call(transfer.types, "Files") !== -1;
    };

    if (dropZone) {
      let dragDepth = 0;
      const setDragState = (active) => dropZone.classList.toggle("is-dragover", active);

      dropZone.addEventListener("dragenter", (event) => {
        if (!eventHasFiles(event)) return;
        event.preventDefault();
        dragDepth += 1;
        setDragState(true);
      });

      dropZone.addEventListener("dragover", (event) => {
        if (!eventHasFiles(event)) return;
        event.preventDefault();
        if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
      });

      dropZone.addEventListener("dragleave", () => {
        // dragleave 的 dataTransfer.types 可能为空，这里无条件递减以可靠复位高亮
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0) setDragState(false);
      });

      dropZone.addEventListener("drop", (event) => {
        if (!eventHasFiles(event)) return;
        event.preventDefault();
        dragDepth = 0;
        setDragState(false);
        const transfer = event.dataTransfer;
        const files = transfer ? transfer.files : null;
        if (!files || !files.length) return;
        if (!canRebuildSelection) {
          setFileError(["当前浏览器不支持拖拽上传，请点击选择文件。"]);
          return;
        }
        addFiles(files);
      });
    }

    // 避免文件被拖到页面空白处时浏览器直接打开文件（离开拖拽区后仅拦截，不处理）
    const guardFileDrop = (event) => {
      if (!eventHasFiles(event)) return;
      if (dropZone && dropZone.contains(event.target)) return;
      event.preventDefault();
    };
    document.addEventListener("dragover", guardFileDrop);
    document.addEventListener("drop", guardFileDrop);

    importForm.addEventListener("submit", (event) => {
      if (submitting) {
        event.preventDefault();
        return;
      }
      if (!selectedFiles.length) {
        event.preventDefault();
        setFileError(["请先选择要导入的 Markdown 文件。"]);
        if (fileInput) fileInput.focus();
        return;
      }
      submitting = true;
      importForm.setAttribute("aria-busy", "true");
      if (submitButton) submitButton.textContent = "正在导入…";
      syncUi();
    });

    // 从往返缓存（bfcache）返回时恢复按钮可用状态
    window.addEventListener("pageshow", () => {
      submitting = false;
      importForm.removeAttribute("aria-busy");
      if (submitButton) submitButton.textContent = "开始导入";
      syncUi();
    });

    syncUi();
  }
})();
