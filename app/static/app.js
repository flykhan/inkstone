/* 「砚边」公共界面交互脚本 — 原生 JS，无依赖。
 *
 * 模块一览：
 *   1. 主题切换（跟随系统 / 手动覆盖 / 无闪烁）
 *   2. 吸顶页头（滚动后加 is-stuck）
 *   3. 返回顶部 / 阅读进度
 *   4. 文章目录（滚动高亮）
 *   5. 代码块工具条与复制
 *   6. 图片灯箱
 *   7. 复制链接
 *   8. 即时搜索（/search 页）
 *   9. 命令面板（⌘K / Ctrl+K / “/”）
 * 所有增强都是渐进式的：禁用 JS 时页面依然可用。
 */
(function () {
  "use strict";

  var root = document.documentElement;
  var doc = document;
  // 「增强真的跑起来了」的标记，供 CSS 区分两套窄屏目录形态：
  //   html.has-js → 右下角 FAB + 底部抽屉（下面的「4b. 窄屏目录抽屉」）
  //   没有 has-js → 目录内联进正文流（窄屏也能跳转，见 style.css「15b.」）
  //
  // 为什么放在 app.js 而不是 <head> 里的 _theme_init.html（调研文档 §4.2 推荐后者）：
  // 放 <head> 里确实能避免「内联目录闪一下再变抽屉」，但它只证明「内联脚本活着」，
  // 证明不了 app.js 活着。实测把 app.js 拦掉（模拟 404 / CSP 拦截 / 语法错误）后，
  // <head> 脚本照样给 html 打上 has-js，于是页面落进「FAB 露出来但点不动、
  // 内联目录又不出现」的半残状态 —— 比「窄屏没有目录」更难用。
  // 放在这里，has-js 才真正等于「抽屉可用」；代价是 app.js 加载失败时
  // 内联目录会先露一瞬（defer 脚本执行前），这个代价远小于半残状态。
  root.classList.add("has-js");
  var reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : { matches: false };

  function $(selector, scope) {
    return (scope || doc).querySelector(selector);
  }

  function $$(selector, scope) {
    return Array.prototype.slice.call((scope || doc).querySelectorAll(selector));
  }

  /* ------------------------------------------------------------------ 1. 主题 */

  var SKIN_KEY = "skin";
  var THEME_KEY = "theme";
  var LINENOS_KEY = "linenos";
  var SKINS = ["ink", "nes", "island", "bubbletea"];
  var THEME_COLORS = {
    ink: { light: "#fbf9f5", dark: "#131210" },
    nes: { light: "#f2efe4", dark: "#14161c" },
    island: { light: "#f8f8f0", dark: "#241f1a" },
    bubbletea: { light: "#f7f6fb", dark: "#201f26" },
  };

  function readStoredSkin() {
    try {
      var value = window.localStorage.getItem(SKIN_KEY);
      return SKINS.indexOf(value) !== -1 ? value : null;
    } catch (error) {
      return null;
    }
  }

  function readStoredTheme() {
    try {
      var value = window.localStorage.getItem(THEME_KEY);
      return value === "dark" || value === "light" ? value : null;
    } catch (error) {
      return null;
    }
  }

  /* 代码行号的本地偏好：只认 "on" / "off"，其余（手改 storage、老版本留下的
     空值）一律当作「没选过」，回落到站点默认。 */
  function readStoredLineNumbers() {
    try {
      var value = window.localStorage.getItem(LINENOS_KEY);
      return value === "on" || value === "off" ? value : null;
    } catch (error) {
      return null;
    }
  }

  function defaultSkin() {
    var value = root.getAttribute("data-default-skin");
    return SKINS.indexOf(value) !== -1 ? value : "ink";
  }

  /* 站点默认行号：服务端在 <html> 上写 data-default-line-numbers（"1" / "0"）。
     缺省、手改数据库写成别的值，都按「不显示」处理 —— 与后端 templating.py 的
     白名单归一保持同一套解释。 */
  function defaultLineNumbers() {
    return root.getAttribute("data-default-line-numbers") === "1" ? "on" : "off";
  }

  function systemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function currentSkin() {
    var value = root.getAttribute("data-skin");
    return SKINS.indexOf(value) !== -1 ? value : "ink";
  }

  function currentLineNumbers() {
    return root.getAttribute("data-line-numbers") === "on" ? "on" : "off";
  }

  function persistValue(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (error) {
      /* 隐私模式下写入失败，忽略即可。 */
    }
  }

  function removeStored(key) {
    try {
      window.localStorage.removeItem(key);
    } catch (error) {
      /* 隐私模式下删除失败，忽略即可。 */
    }
  }

  function syncThemeColor() {
    var meta = doc.querySelector('meta[name="theme-color"]');
    if (!meta) {
      return;
    }
    var skinColors = THEME_COLORS[currentSkin()] || THEME_COLORS.ink;
    meta.setAttribute("content", skinColors[root.getAttribute("data-theme") === "dark" ? "dark" : "light"]);
  }

  function syncAppearance() {
    var skin = currentSkin();
    var themeMode = readStoredTheme() || "system";
    var lineNumbers = currentLineNumbers();
    $$(".js-skin-option").forEach(function (button) {
      button.setAttribute("aria-pressed", button.getAttribute("data-skin-value") === skin ? "true" : "false");
    });
    $$(".js-theme-option").forEach(function (button) {
      button.setAttribute("aria-pressed", button.getAttribute("data-theme-value") === themeMode ? "true" : "false");
    });
    $$(".js-linenos-option").forEach(function (button) {
      button.setAttribute("aria-pressed", button.getAttribute("data-linenos-value") === lineNumbers ? "true" : "false");
    });
  }

  function closeAppearance(element) {
    var menu = element && element.closest ? element.closest("details.appearance") : null;
    if (menu) {
      menu.open = false;
    }
  }

  function applySkin(skin, options) {
    var settings = options || {};
    var next = SKINS.indexOf(skin) !== -1 ? skin : "ink";
    root.setAttribute("data-skin", next);
    if (settings.persist) {
      persistValue(SKIN_KEY, next);
    }
    syncThemeColor();
    syncAppearance();
  }

  function applyTheme(theme, options) {
    var settings = options || {};
    var next = theme === "dark" ? "dark" : "light";
    root.setAttribute("data-theme", next);
    root.style.colorScheme = next;
    if (settings.persist) {
      persistValue(THEME_KEY, next);
    } else if (settings.clearStored) {
      removeStored(THEME_KEY);
    }
    syncThemeColor();
    syncAppearance();
  }

  /* 行号开关：属性是唯一真源（CSS 靠 [data-line-numbers="on"] 生效），
     localStorage 只是「记住访客的选择」。persist 由调用方决定 ——
     启动时读出来的值不该被写回去，否则后台改默认值永远不生效。 */
  function applyLineNumbers(value, options) {
    var settings = options || {};
    var next = value === "on" ? "on" : "off";
    root.setAttribute("data-line-numbers", next);
    if (settings.persist) {
      persistValue(LINENOS_KEY, next);
    }
    // 只在打开时拆行：关掉时保留已经拆好的 DOM，交给 CSS 退回 inline，
    // 反复开关不会重复拆、也不会出现「关掉再开就多套一层」的问题。
    // 这里的调用在启动阶段可能是空跑（.code-block 外壳还没建），
    // 真正生效的那次在代码块外壳循环之后，见 renderCodeLines 的调用点。
    if (next === "on") {
      renderCodeLines();
    }
    syncAppearance();
  }

  applySkin(readStoredSkin() || defaultSkin(), { persist: false });
  applyTheme(readStoredTheme() || systemTheme(), { persist: false });
  applyLineNumbers(readStoredLineNumbers() || defaultLineNumbers(), { persist: false });

  $$(".js-skin-option").forEach(function (button) {
    button.addEventListener("click", function () {
      applySkin(button.getAttribute("data-skin-value"), { persist: true });
      closeAppearance(button);
    });
  });

  $$(".js-theme-option").forEach(function (button) {
    button.addEventListener("click", function () {
      var value = button.getAttribute("data-theme-value");
      if (value === "system") {
        applyTheme(systemTheme(), { clearStored: true });
      } else {
        applyTheme(value, { persist: true });
      }
      closeAppearance(button);
    });
  });

  $$(".js-linenos-option").forEach(function (button) {
    button.addEventListener("click", function () {
      applyLineNumbers(button.getAttribute("data-linenos-value"), { persist: true });
      closeAppearance(button);
    });
  });

  var appearanceMenus = $$("details.appearance");
  appearanceMenus.forEach(function (menu) {
    var summary = $("summary", menu);
    menu.addEventListener("toggle", function () {
      if (!menu.open) {
        return;
      }
      appearanceMenus.forEach(function (other) {
        if (other !== menu) {
          other.open = false;
        }
      });
    });
    menu.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        menu.open = false;
        if (summary) {
          summary.focus();
        }
      }
    });
  });

  doc.addEventListener("click", function (event) {
    appearanceMenus.forEach(function (menu) {
      if (menu.open && !menu.contains(event.target)) {
        menu.open = false;
      }
    });
  });

  if (window.matchMedia) {
    var mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    var onSystemTheme = function (event) {
      if (!readStoredTheme()) {
        applyTheme(event.matches ? "dark" : "light", { persist: false });
      }
    };
    if (typeof mediaQuery.addEventListener === "function") {
      mediaQuery.addEventListener("change", onSystemTheme);
    } else if (typeof mediaQuery.addListener === "function") {
      mediaQuery.addListener(onSystemTheme);
    }
  }

  window.addEventListener("storage", function (event) {
    if (event.key === SKIN_KEY) {
      applySkin(readStoredSkin() || defaultSkin(), { persist: false });
    } else if (event.key === THEME_KEY) {
      applyTheme(readStoredTheme() || systemTheme(), { persist: false });
    } else if (event.key === LINENOS_KEY) {
      applyLineNumbers(readStoredLineNumbers() || defaultLineNumbers(), { persist: false });
    }
  });

  /* --------------------------------------------------------- 2. 吸顶页头状态 */

  var topbar = $("#topbar");
  var scrollScheduled = false;

  function syncTopbar() {
    scrollScheduled = false;
    if (!topbar) {
      return;
    }
    var offset = window.scrollY || window.pageYOffset || 0;
    topbar.classList.toggle("is-stuck", offset > 8);
  }

  function onScroll() {
    if (scrollScheduled) {
      return;
    }
    scrollScheduled = true;
    window.requestAnimationFrame(syncTopbar);
  }

  if (topbar) {
    syncTopbar();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  /* ------------------------------------------------- 2b. 锚点跳转的顶栏偏移
   *
   * 症状：手机上点目录项跳过去，目标标题的上半截被吸顶导航栏盖住。
   *
   * 根因：CSS 里那条 html { scroll-padding-top: calc(var(--header-h) + 20px) } 用的是一个
   * **写死**的 --header-h（style.css 里 68px），可顶栏在窄屏下会换成两行 ——
   * style.css 的 @media (max-width:699px) 让 .topbar__inner 换行、把 .nav 挪到第二行，
   * 实测高度 108px。于是偏移只有 88px，比顶栏底边少 20px，标题正好被盖住 20px。
   * 桌面端顶栏 69px，偏移 89px 反而多出 19px 空隙，所以只有手机出问题。
   * 同一个根因还会咬到 #comments、#comment-<id> 这类评论永久链接和跳正文的 #main：
   * 那些目标元素上都没有 scroll-margin-top，只能吃 html 这一条全局偏移。
   *
   * 为什么用 JS 量真实高度，而不是在窄屏断点里把偏移写死成更大的值：
   * 顶栏高度不是断点的函数，是**内容**的函数。它随品牌行是否换行、导航项在窄屏下要不要
   * 横向滚动、用户字号（rem 基准、浏览器放大字体）、以及皮肤而变 —— 光四套皮肤给
   * .topbar 的 border-bottom 就不一样（ink 1px 透明 / nes 3px / island 1px /
   * bubbletea 1.5px），高度天然差好几 px。写死断点只能修好「今天这一个视口」，
   * 换个皮肤、改个字号、文案变长就又失准，而且失准的方向永远是「留不够」，
   * 正好是用户会撞上的那一侧。量顶栏真实高度则对上面每一条变化都自动跟随。
   *
   * 偏移量取「顶栏高度 + 20px」：这 20px 是标题与导航栏之间的呼吸空间，沿用 CSS 原本
   * 写的 +20px，这样桌面端 69 + 20 = 89px 和原来的 88px 几乎没差别，不会把已经正常的
   * 宽屏行为改坏；20px 也落在建议的 16–24px 区间中段，实测手机上标题顶边完整露出、
   * 上方留白不显空。
   *
   * 降级：没有 JS 时写不进这条 inline style，退回 CSS 的 88px（手机上仍会被挡 20px）。
   * 这是渐进增强的代价 —— 目录跳转本身照样可用，只是落点偏上；而且 app.js 一旦挂掉，
   * 窄屏目录本来就会退化成内联目录（见开头 has-js 的注释），不会更难用。
   */
  var ANCHOR_BREATH = 20;

  function syncAnchorOffset() {
    if (!topbar) {
      return;
    }
    // 量 .topbar 的外框高度（含边框），不是那个写死的 min-height token。
    // 用 getBoundingClientRect 而不是 offsetHeight：前者带小数，配合下面的 round
    // 不会因为亚像素布局在 107.5 / 108 之间来回抖。
    var height = topbar.getBoundingClientRect().height;
    if (!height) {
      // 顶栏还没参与布局（display:none、隐藏页签里初始化、打印预览）时不要写 0：
      // 那会把偏移压成 20px，标题直接顶到视口上沿，比不修还糟。
      return;
    }
    // 写 inline style 是为了盖住 style.css 里那条 html { scroll-padding-top }，
    // 本次不动 CSS 文件（另一个会话在改）。inline 的优先级足够压过它。
    root.style.scrollPaddingTop = Math.round(height + ANCHOR_BREATH) + "px";
  }

  // resize / 转屏会连着触发几十次，防抖一下：偏移只决定「下一次跳转落在哪」，
  // 不需要逐帧跟着，晚 120ms 生效完全感知不到。
  var anchorTimer = 0;
  function scheduleAnchorOffset() {
    window.clearTimeout(anchorTimer);
    anchorTimer = window.setTimeout(syncAnchorOffset, 120);
  }

  if (topbar) {
    syncAnchorOffset();

    // ResizeObserver 盯着顶栏本身，比 window.resize 稳：字体加载完、皮肤切换、
    // 导航项增减、用户改字号都会让顶栏变高，却都不会触发 window.resize。
    // 有它之后，下面几个监听基本只是兜底（给没有 RO 的老浏览器）。
    if (typeof window.ResizeObserver === "function") {
      new window.ResizeObserver(syncAnchorOffset).observe(topbar);
    }

    window.addEventListener("resize", scheduleAnchorOffset);
    // 转屏：现代浏览器转屏也会发 resize，但 iOS Safari 上时序偏早（布局还没 settle），
    // 单独再收一次；配合防抖，多这一次没有额外开销。
    window.addEventListener("orientationchange", scheduleAnchorOffset);

    // 中文字体（本站自托管，见 app/static/fonts）加载完顶栏高度可能变，字体一到位
    // 就重量一次。更晚才加载的字体由上面的 ResizeObserver 兜住。
    if (doc.fonts && doc.fonts.ready && typeof doc.fonts.ready.then === "function") {
      doc.fonts.ready.then(syncAnchorOffset);
    }
  }

  // 页头品牌链接的可访问名：模板给它写了 aria-label="<站点名> · 首页"，可副标题
  // .brand__sub 是「窄屏 display:none、宽屏才显示」，于是「可见文字」随断点变化，
  // 固定写死的标签迟早对不上——宽屏下可见「砚边 写字的地方」，标签却只有「砚边 · 首页」，
  // 违反 WCAG 2.5.3（标签必须包含可见文字），axe 的 label-content-name-mismatch 每页必报。
  // 与其让标签去追断点，不如撤掉这层多余命名，让名称直接来自链接里的可见文字。
  var brand = $(".brand");
  if (brand) {
    brand.removeAttribute("aria-label");
  }

  /* --------------------------------------------------- 3. 返回顶部 / 阅读进度 */

  var toTop = $("#to-top");
  if (toTop) {
    var updateToTop = function () {
      var visible = (window.scrollY || window.pageYOffset || 0) > 560;
      toTop.classList.toggle("is-visible", visible);
      // 隐藏态要同时退出 Tab 序列：opacity/visibility 只挡住视觉与指针，
      // 键盘焦点依然能落到这个看不见的按钮上（aria-hidden 里的可聚焦元素）。
      // visibility: hidden 在 CSS 里已经让它不可聚焦，这里再兜一层 tabindex，
      // 免得将来有人把 .to-top 的 visibility 去掉又悄悄复发。
      toTop.tabIndex = visible ? 0 : -1;
      toTop.setAttribute("aria-hidden", visible ? "false" : "true");
    };
    updateToTop();
    window.addEventListener("scroll", updateToTop, { passive: true });
    window.addEventListener("resize", updateToTop);
    toTop.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: reduceMotion.matches ? "auto" : "smooth" });
    });
  }

  var progress = $("#reading-progress");
  if (progress && doc.body.classList.contains("page--article")) {
    var updateProgress = function () {
      var height = doc.documentElement.scrollHeight - window.innerHeight;
      var ratio = height > 0 ? Math.min(1, Math.max(0, (window.scrollY || 0) / height)) : 0;
      progress.style.transform = "scaleX(" + ratio + ")";
    };
    updateProgress();
    window.addEventListener("scroll", updateProgress, { passive: true });
    window.addEventListener("resize", updateProgress);
  }

  var comments = $("#comments");
  if (comments && window.location.hash === "#comments") {
    comments.classList.add("is-targeted");
  }

  /* --------------------------------------------------------------- 4. 文章目录 */

  var tocList = $("#toc-list");
  if (tocList) {
    // 正文层级由渲染器归一到 h2–h4（app/markdown_render.py 的 _normalize_headings），
    // 所以目录按 h2/h3/h4 三级取，条目数与标题数才对得上；缩进由 CSS 的
    // .toc__item--h3 / .toc__item--h4 跟着层级走。
    var headings = $$("#article-body h2[id], #article-body h3[id], #article-body h4[id]");
    var tocLinks = [];
    // 目录项点击时要先关掉窄屏抽屉（见 4b），但 4b 的实现在这个 forEach 之后。
    // 先放一个空实现占位，4b 初始化成功后会把它替换掉 —— 这样点击处理器里
    // 可以直接写 closeToc()，不必依赖 var 提升的初始化顺序（那很容易踩空）。
    var closeToc = function () {};

    if (headings.length === 0) {
      var empty = doc.createElement("li");
      empty.className = "toc__empty";
      empty.textContent = "本文暂无小节";
      tocList.appendChild(empty);
      var tocNav = $("#post-toc");
      if (tocNav) {
        tocNav.hidden = true;
      }
      // 没有小节就没有目录：给 <html> 打个标记，CSS 据此藏掉右下角的 FAB，
      // 免得出现一个点了只弹出空盒子的按钮（见 style.css「15b.」）。
      root.classList.add("toc-empty");
    } else {
      headings.forEach(function (heading, index) {
        if (!heading.id) {
          heading.id = "section-" + (index + 1);
        }
        var item = doc.createElement("li");
        item.className = "toc__item toc__item--" + heading.tagName.toLowerCase();
        var link = doc.createElement("a");
        link.href = "#" + heading.id;
        // 标题里可能带有 .header-anchor（渲染器追加的 # 链接），目录里不要重复显示。
        var labelSource = heading.cloneNode(true);
        labelSource.querySelectorAll(".header-anchor").forEach(function (node) {
          node.remove();
        });
        link.textContent = (labelSource.textContent || "").trim();
        link.addEventListener("click", function (event) {
          event.preventDefault();
          // 先关抽屉（解锁滚动、摘掉背景 inert），再滚动。
          // 顺序反了会被 html.toc-open 的 overflow:hidden 吃掉 scrollIntoView。
          closeToc();
          heading.scrollIntoView({
            behavior: reduceMotion.matches ? "auto" : "smooth",
            block: "start",
          });
          history.replaceState(null, "", "#" + heading.id);
        });
        item.appendChild(link);
        tocList.appendChild(item);
        tocLinks.push({ link: link, heading: heading });
      });

      var setActive = function (active) {
        tocLinks.forEach(function (entry) {
          var isActive = entry === active;
          entry.link.parentElement.classList.toggle("is-active", isActive);
          // 读屏要知道「读到哪了」：视觉上的 .is-active 对它们不可见。
          // 用 location（当前阅读位置）而不是 true，语义更准。
          if (isActive) {
            entry.link.setAttribute("aria-current", "location");
          } else {
            entry.link.removeAttribute("aria-current");
          }
        });
      };

      var syncToc = function () {
        var offset = (window.scrollY || 0) + 140;
        var current = tocLinks[0];
        tocLinks.forEach(function (entry) {
          if (entry.heading.offsetTop <= offset) {
            current = entry;
          }
        });
        setActive(current);
      };

      var tocScheduled = false;
      window.addEventListener(
        "scroll",
        function () {
          if (tocScheduled) {
            return;
          }
          tocScheduled = true;
          window.requestAnimationFrame(function () {
            tocScheduled = false;
            syncToc();
          });
        },
        { passive: true }
      );
      syncToc();

      /* ---------------------------------------------- 4b. 窄屏目录抽屉
       *
       * 断点与 .article__layout 的两列断点严格对齐（< 1100px 才启用）。
       * 桌面端 .article__aside 是 sticky 侧栏，这里一个模态状态都不该进 ——
       * 所以 openToc 里还有一道宽度闸，双保险。
       *
       * 状态机只有两个状态：收起 / 打开。所有入口（FAB、遮罩、Esc、关闭按钮、
       * 点目录项、视口变宽）都收敛到 openToc / closeToc 两个函数，且两者都幂等，
       * 双击、重复事件都不会把状态弄脏。
       */
      var tocFab = $("#toc-fab");
      var tocScrim = $("#toc-scrim");
      var tocAside = $("#post-aside");
      var tocClose = $("#toc-close");
      var tocMQ = window.matchMedia ? window.matchMedia("(max-width: 1099.98px)") : null;

      if (tocFab && tocScrim && tocAside) {
        var tocOpen = false;
        var tocReturnFocus = null;
        var inerted = [];

        // 焦点隔离用 inert 而不是手写 Tab 环：inert 会同时把元素从 Tab 序列和
        // 辅助技术树里摘掉，比「监听 keydown 拦 Tab」稳得多（后者拦不住屏幕
        // 阅读器的虚拟光标，也拦不住 F6 之类的浏览器快捷键）。
        // 做法：把 aside 祖先链上每一层的「兄弟节点」全部 inert 掉。
        //
        // 但 FAB 和遮罩必须排除：它们是抽屉自己的操作入口，inert 会把它们
        // 从 hit-testing 里摘掉（不是只摘 Tab），结果遮罩点不动、FAB 也点不动，
        // 抽屉只能靠 Esc 关 —— 实测踩过这个坑。
        var TOC_OWN = ".toc-fab, .toc-scrim";
        var inertSiblings = function (el) {
          while (el && el !== doc.body) {
            var kids = el.parentNode.children;
            for (var i = 0; i < kids.length; i++) {
              if (
                kids[i] !== el &&
                !kids[i].hasAttribute("inert") &&
                !kids[i].matches(TOC_OWN)
              ) {
                kids[i].setAttribute("inert", "");
                inerted.push(kids[i]);
              }
            }
            el = el.parentNode;
          }
        };
        var clearInert = function () {
          inerted.forEach(function (node) {
            node.removeAttribute("inert");
          });
          inerted = [];
        };

        var openToc = function () {
          if (tocOpen) {
            return;
          }
          // 宽度闸：宽屏下 aside 是 sticky 侧栏，绝不能进模态状态
          // （否则整页 inert + 锁滚动，页面直接卡死）。
          if (tocMQ && !tocMQ.matches) {
            return;
          }
          tocOpen = true;
          tocReturnFocus = doc.activeElement;

          tocAside.classList.add("is-open");
          tocScrim.classList.add("is-open");
          tocFab.setAttribute("aria-expanded", "true");

          // 模态语义只在「有 JS 且真的打开了」时才加：无 JS 时 aside 是
          // 内联的普通区域，挂 role=dialog 是错的。
          tocAside.setAttribute("role", "dialog");
          tocAside.setAttribute("aria-modal", "true");
          tocAside.setAttribute("aria-label", "文章目录");

          inertSiblings(tocAside);
          root.classList.add("toc-open");

          // 抽屉打开时命令面板还浮在 top layer 上会两个浮层叠着很怪，顺手关掉。
          // （命令面板的处理器里也会反向调 closeToc，两边都兜。）
          var cmdk = $("#cmdk");
          if (cmdk && cmdk.open && typeof cmdk.close === "function") {
            cmdk.close();
          }

          // 焦点进抽屉：优先当前高亮项，其次第一项，最后关闭按钮。
          var target =
            tocAside.querySelector(".toc__item.is-active a") ||
            tocAside.querySelector(".toc__item a") ||
            tocClose;
          if (target) {
            // 同步聚焦即可。曾经这里套了一层 requestAnimationFrame，是为了绕开
            // 「visibility 还在过渡里 → 浏览器认为抽屉不可聚焦」的坑；根因已在
            // style.css 的「15b.」里用 transition-delay 修掉（visibility 不再参与
            // 过渡动画），所以不必再等一帧。
            target.focus({ preventScroll: true });
            // 抽屉的 .toc__list 有自己的滚动条，nearest 只做最小滚动。
            if (target.scrollIntoView) {
              target.scrollIntoView({ block: "nearest" });
            }
          }
        };

        closeToc = function () {
          if (!tocOpen) {
            return;
          }
          tocOpen = false;

          tocAside.classList.remove("is-open");
          tocScrim.classList.remove("is-open");
          tocFab.setAttribute("aria-expanded", "false");

          // 先摘 inert 再归还焦点：FAB 就在被 inert 的祖先链上，
          // 顺序反了焦点会落不回去。
          clearInert();
          root.classList.remove("toc-open");

          // 摘掉模态语义，回到「普通区域」。aria-label 不删 —— aside 模板里
          // 本来就写着「文章目录」，删了反而把标签弄丢。
          tocAside.removeAttribute("role");
          tocAside.removeAttribute("aria-modal");

          // 焦点归还：优先回到打开前的元素，但它可能是 <body>（点击 FAB 时
          // 焦点未必在 FAB 上，比如读屏用户的虚拟光标、或脚本触发的点击），
          // 这时退回 FAB —— 抽屉只能由 FAB 打开，回到触发器才是对的落点。
          var back =
            tocReturnFocus && tocReturnFocus !== doc.body && typeof tocReturnFocus.focus === "function"
              ? tocReturnFocus
              : tocFab;
          tocReturnFocus = null;
          // 与打开时同理：等一帧，确保浏览器已经处理完 inert 的摘除
          // （同一帧里 focus 一个刚脱离 inert 的元素会被忽略）。
          window.requestAnimationFrame(function () {
            back.focus({ preventScroll: true });
          });
        };

        tocFab.addEventListener("click", function () {
          if (tocOpen) {
            closeToc();
          } else {
            openToc();
          }
        });

        if (tocClose) {
          tocClose.addEventListener("click", closeToc);
        }

        // 点遮罩关闭。遮罩是纯装饰热区，不带 role / aria。
        tocScrim.addEventListener("click", closeToc);

        // Esc 关闭：挂在 document 上，因为焦点可能落在抽屉里的任意一项。
        doc.addEventListener("keydown", function (event) {
          if (event.key === "Escape" && tocOpen) {
            event.preventDefault();
            closeToc();
          }
        });

        // 视口从窄变宽时必须收尾 —— 这是本方案最容易漏、后果也最重的一条：
        // 宽屏下 .article__aside 变回 sticky 侧栏（正常显示），但它身上还挂着
        // role=dialog + aria-modal、背景还 inert 着、html 还 overflow:hidden，
        // 整页点不动、滚不动。
        var onTocMQ = function () {
          if (!tocMQ.matches) {
            closeToc();
            // closeToc 在 tocOpen 为 false 时会早退，这两行保证即使状态不同步
            // 也不会把 is-open 留在宽屏的侧栏上。
            tocAside.classList.remove("is-open");
            tocScrim.classList.remove("is-open");
          }
        };
        if (tocMQ) {
          if (typeof tocMQ.addEventListener === "function") {
            tocMQ.addEventListener("change", onTocMQ);
          } else if (typeof tocMQ.addListener === "function") {
            tocMQ.addListener(onTocMQ); // Safari <14 只有 addListener
          }
        }

        // 命令面板（⌘K / Ctrl+K / “/”）与抽屉抢浮层：抽屉开着时按快捷键，
        // 先收抽屉再让面板打开，避免两个浮层叠在一起。
        doc.addEventListener("keydown", function (event) {
          var isPalette =
            ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") ||
            event.key === "/";
          if (isPalette && tocOpen) {
            closeToc();
          }
        });
      }
    }
  }

  /* ------------------------------------------------------- 5. 代码块工具条 / 复制 */

  function legacyCopy(text) {
    return new Promise(function (resolve, reject) {
      try {
        var area = doc.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "");
        area.setAttribute("aria-hidden", "true");
        area.style.position = "fixed";
        area.style.top = "-9999px";
        area.style.opacity = "0";
        doc.body.appendChild(area);
        area.select();
        area.setSelectionRange(0, area.value.length);
        var ok = doc.execCommand("copy");
        doc.body.removeChild(area);
        if (ok) {
          resolve();
        } else {
          reject(new Error("copy failed"));
        }
      } catch (error) {
        reject(error);
      }
    });
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return legacyCopy(text);
  }

  /* 只替换按钮里的文本节点，保留 svg 图标（复制链接按钮是「图标 + 文字」结构）。 */
  function flashButton(button, ok, okText, failText) {
    var label = button.querySelector("span") || button;
    if (label.dataset.original === undefined) {
      label.dataset.original = label.textContent;
    }
    button.classList.toggle("is-copied", ok);
    button.classList.toggle("is-failed", !ok);
    label.textContent = ok ? okText : failText;
    window.clearTimeout(button._flashTimer);
    button._flashTimer = window.setTimeout(function () {
      button.classList.remove("is-copied", "is-failed");
      label.textContent = label.dataset.original;
    }, 1600);
  }

  $$(".prose pre").forEach(function (pre) {
    var parent = pre.parentElement;
    if (!parent || parent.classList.contains("code-block__shell")) {
      return;
    }

    // 服务端高亮后的结构是 <div class="language-x highlight"><pre>…</pre></div>，
    // 直接把工具条挂进这个 div，避免再套一层导致内边距翻倍。
    var shell = null;
    if (parent.classList.contains("highlight") || parent.classList.contains("codehilite")) {
      shell = parent;
      if (shell.classList.contains("code-block")) {
        return;
      }
      shell.classList.add("code-block", "code-block__shell");
    } else {
      if (parent.classList.contains("code-block")) {
        return;
      }
      shell = doc.createElement("div");
      shell.className = "code-block";
      pre.parentNode.insertBefore(shell, pre);
      shell.appendChild(pre);
    }

    var code = pre.querySelector("code") || pre;
    var language = "code";
    var className = (shell.className || "") + " " + (code.className || "");
    var match = /language-([\w-]+)/.exec(className);
    if (match && match[1] !== "text") {
      language = match[1];
    }

    var bar = doc.createElement("div");
    bar.className = "code-block__bar";

    var label = doc.createElement("span");
    label.className = "code-block__lang";
    label.textContent = language;
    bar.appendChild(label);

    var copyButton = doc.createElement("button");
    copyButton.type = "button";
    copyButton.className = "code-block__copy";
    copyButton.textContent = "复制";
    copyButton.addEventListener("click", function () {
      copyText(code.textContent).then(
        function () {
          flashButton(copyButton, true, "已复制", "复制失败");
        },
        function () {
          flashButton(copyButton, false, "已复制", "复制失败");
        }
      );
    });
    bar.appendChild(copyButton);
    shell.insertBefore(bar, shell.firstChild);

    // 横向溢出的代码块要能被键盘读到：overflow-x:auto 的 <pre> 不可聚焦时，
    // 键盘用户既滚不到被裁掉的那半行代码，读屏也不会告诉他右边还有内容。
    // 只在「真的溢出」时才加 tabindex/role/aria-label，否则一篇长文会凭空多出
    // 几十个空的 Tab 停靠点——对键盘用户来说，噪音和缺失一样糟。
    // （表格的 .table-scroll 由 markdown_render._wrap_tables 在服务端就带好了
    //   role=region + tabindex=0，这里只管 <pre>，不重复加。）
    var syncScrollRegion = function (overflows) {
      if (overflows) {
        if (pre.dataset.scrollRegion !== "1") {
          pre.dataset.scrollRegion = "1";
          pre.setAttribute("tabindex", "0");
          pre.setAttribute("role", "region");
          pre.setAttribute("aria-label", "代码块，可横向滚动");
        }
      } else if (pre.dataset.scrollRegion === "1") {
        // 用 data 标记认领自己加过的属性，避免误删作者或模板本来就写上的语义
        delete pre.dataset.scrollRegion;
        pre.removeAttribute("tabindex");
        pre.removeAttribute("role");
        pre.removeAttribute("aria-label");
      }
    };

    var checkScroll = function () {
      var overflows = pre.scrollWidth - pre.clientWidth > 4;
      shell.classList.toggle("is-scrollable", overflows);
      syncScrollRegion(overflows);
    };
    checkScroll();
    window.addEventListener("resize", checkScroll);
    // 字体或图片加载完行宽会变，resize 不会被这种变化触发，所以 load 后再量一次
    window.addEventListener("load", checkScroll, { once: true });
  });

  /* ------------------------------------------------- 5.5 代码块按行拆分（行号） */

  /* 行号不是写进 DOM 的文本，而是 CSS counter 画在 .code-line::before 上的；
     DOM 这边只负责「一行一个块级 span」。CSS 见 style.css 第 18 节，
     开关是 <html> 上的 data-line-numbers="on" / "off"。

     为什么要递归遍历而不是 innerHTML.split("\n")：
     Pygments 的多行字符串 / 多行注释会把 \n 包在 <span class="s2"> 之类里面，
     直接切字符串会把标签切成两半，页面当场烂掉。

     遍历时维护四样东西：
       lines   —— 已经收工的行的节点数组
       current —— 当前这一行正在攒的顶层节点
       tail    —— 新节点该挂到哪里（null = 挂到 current 顶层）
       stack   —— 当前打开着的祖先元素（也就是 Pygments 的 token <span>）
     文本节点里每遇到一个 \n：先把当前行收工，再把 stack 里每一层各 clone 一个
     空壳接到新行行首。于是
       <span class="s2">"""第一行
       第二行"""</span>
     会变成两行各自带一个 <span class="s2">，语法着色不丢、标签结构完整。 */
  function splitCodeIntoLines(code) {
    var text = code.textContent;
    // 原文是否以换行结尾，决定最后一行要不要补回那个 \n（见下面注释）。
    var endsWithNewline = /\n$/.test(text);
    var lines = [];
    var current = [];
    var tail = null;
    var stack = [];

    function appendNode(node) {
      if (tail) {
        tail.appendChild(node);
      } else {
        current.push(node);
      }
    }

    /* 收工一行：把 current 存档，然后按祖先栈补一圈空壳当作新行开头。
       空行同样要收（current 为空就存一个空数组），否则行号会跳号。 */
    function endLine() {
      lines.push(current);
      current = [];
      tail = null;
      for (var i = 0; i < stack.length; i++) {
        var shell = stack[i].cloneNode(false);
        if (tail) {
          tail.appendChild(shell);
        } else {
          current.push(shell);
        }
        tail = shell;
      }
    }

    function walk(node) {
      if (node.nodeType === 3) {
        // 文本节点：按 \n 切开。split 的结果里，每一刀的「后半段」属于下一行。
        var parts = node.nodeValue.split("\n");
        for (var i = 0; i < parts.length; i++) {
          if (i > 0) {
            endLine();
          }
          if (parts[i]) {
            appendNode(doc.createTextNode(parts[i]));
          }
        }
        return;
      }
      if (node.nodeType !== 1) {
        // 注释之类的节点不参与排版，直接跳过（Pygments 不产出它们）。
        return;
      }
      // 元素节点：浅克隆（保留标签、class、style），原节点丢掉，
      // 子节点递归进去 —— 换行时才能把这一层「续」到下一行。
      var clone = node.cloneNode(false);
      appendNode(clone);
      stack.push(clone);
      tail = clone;
      var child = node.firstChild;
      while (child) {
        walk(child);
        child = child.nextSibling;
      }
      stack.pop();
      // 回到父级：父级还在栈里就挂父级，否则挂回当前行顶层。
      tail = stack.length ? stack[stack.length - 1] : null;
    }

    var node = code.firstChild;
    while (node) {
      walk(node);
      node = node.nextSibling;
    }
    // 收尾：最后一行有内容才收；一行都没有（空代码块）也要收一个，
    // 否则整个块连一个 .code-line 都没有。
    // 原文以 \n 结尾时，split 会多出一个「尾随空串」——它只是换行符本身、
    // 不是一行内容，收了就会凭空多一行空行、行号多一号，所以这里不收。
    if (current.length || !lines.length) {
      lines.push(current);
    }

    // 把换行符补回 DOM：拆行之后行与行之间不再有 \n 分隔，直接读
    // code.textContent 会把多行粘成一行，而复制按钮读的正是它。
    // 补回后 textContent 与原文逐字节一致，复制逻辑一行都不用改；
    // 行尾这个 \n 落在块级 .code-line 内部，浏览器不会为它多画一个空行。
    var total = lines.length;
    lines.forEach(function (nodes, index) {
      if (index < total - 1 || endsWithNewline) {
        nodes.push(doc.createTextNode("\n"));
      }
    });

    var fragment = doc.createDocumentFragment();
    lines.forEach(function (nodes) {
      var line = doc.createElement("span");
      line.className = "code-line";
      nodes.forEach(function (child) {
        line.appendChild(child);
      });
      fragment.appendChild(line);
    });
    code.textContent = "";
    code.appendChild(fragment);
  }

  /* 只拆还没拆过的 code：data-lines-ready 是幂等标记。
     反复开关行号只会拆一次，不会把已有的 .code-line 再拆一层。 */
  function renderCodeLines() {
    $$(".prose .code-block pre code").forEach(function (code) {
      if (code.dataset.linesReady === "1") {
        return;
      }
      if (code.querySelector(".code-line")) {
        // 已经被拆过（上一次运行、或别的脚本先跑了），认领标记后跳过。
        code.dataset.linesReady = "1";
        return;
      }
      splitCodeIntoLines(code);
      code.dataset.linesReady = "1";
    });
  }

  // 拆行依赖 .code-block 外壳，必须等上面那个循环把外壳建完再跑。
  // 关掉行号时不拆：DOM 保持原样最省，需要时再由 applyLineNumbers 触发。
  if (currentLineNumbers() === "on") {
    renderCodeLines();
  }

  /* ------------------------------------------------------------- 6. 图片灯箱 */

  var proseImages = $$(".prose img");
  if (proseImages.length && typeof HTMLDialogElement !== "undefined") {
    var lightbox = doc.createElement("dialog");
    lightbox.className = "image-lightbox";

    var closeButton = doc.createElement("button");
    closeButton.type = "button";
    closeButton.className = "image-lightbox__close";
    closeButton.setAttribute("aria-label", "关闭大图");
    closeButton.textContent = "×";

    var figure = doc.createElement("figure");
    figure.className = "image-lightbox__figure";
    var bigImage = doc.createElement("img");
    bigImage.className = "image-lightbox__img";
    bigImage.alt = "";
    var caption = doc.createElement("figcaption");
    caption.className = "image-lightbox__caption";
    figure.appendChild(bigImage);
    figure.appendChild(caption);
    lightbox.appendChild(figure);
    lightbox.appendChild(closeButton);
    doc.body.appendChild(lightbox);

    var lastTrigger = null;

    var closeLightbox = function () {
      if (lightbox.open) {
        lightbox.close();
      }
      doc.body.classList.remove("lightbox-open");
      if (lastTrigger && lastTrigger.focus) {
        lastTrigger.focus();
      }
    };

    proseImages.forEach(function (image) {
      image.classList.add("is-zoomable");
      image.tabIndex = 0;
      image.setAttribute("role", "button");
      image.setAttribute("aria-label", "查看大图" + (image.alt ? "：" + image.alt : ""));

      var openLightbox = function () {
        lastTrigger = image;
        bigImage.src = image.currentSrc || image.src;
        bigImage.alt = image.alt || "";
        var alt = image.alt || "";
        caption.textContent = alt;
        caption.hidden = !alt;
        lightbox.showModal();
        doc.body.classList.add("lightbox-open");
      };

      image.addEventListener("click", openLightbox);
      image.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          openLightbox();
        }
      });
    });

    closeButton.addEventListener("click", closeLightbox);
    lightbox.addEventListener("click", function (event) {
      if (event.target === lightbox) {
        closeLightbox();
      }
    });
    lightbox.addEventListener("close", function () {
      doc.body.classList.remove("lightbox-open");
    });
  }

  /* ------------------------------------------------------------- 7. 复制链接 */

  $$("[data-share-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      copyText(window.location.href).then(
        function () {
          flashButton(button, true, "已复制链接", "复制失败");
        },
        function () {
          flashButton(button, false, "已复制链接", "复制失败");
        }
      );
    });
  });

  /* --------------------------------------------------------- 8. 即时搜索（搜索页） */

  function highlight(text, query) {
    var fragment = doc.createDocumentFragment();
    var source = text || "";
    if (!query) {
      fragment.appendChild(doc.createTextNode(source));
      return fragment;
    }
    var lowerSource = source.toLowerCase();
    var lowerQuery = query.toLowerCase();
    var index = 0;
    while (true) {
      var found = lowerSource.indexOf(lowerQuery, index);
      if (found === -1) {
        fragment.appendChild(doc.createTextNode(source.slice(index)));
        break;
      }
      if (found > index) {
        fragment.appendChild(doc.createTextNode(source.slice(index, found)));
      }
      var mark = doc.createElement("mark");
      mark.className = "hl";
      mark.textContent = source.slice(found, found + query.length);
      fragment.appendChild(mark);
      index = found + query.length;
    }
    return fragment;
  }

  function buildEntry(post, query) {
    var article = doc.createElement("article");
    article.className = "entry" + (post.cover_url ? " entry--media" : "");

    var body = doc.createElement("div");
    body.className = "entry__body";

    var meta = doc.createElement("p");
    meta.className = "entry__meta";
    var time = doc.createElement("time");
    var date = new Date(post.published_at);
    if (!isNaN(date.getTime())) {
      time.dateTime = post.published_at;
      time.textContent = date.toLocaleDateString("zh-CN", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
      });
    }
    meta.appendChild(time);
    var dot = doc.createElement("span");
    dot.className = "dot";
    dot.setAttribute("aria-hidden", "true");
    meta.appendChild(dot);
    var reading = doc.createElement("span");
    reading.textContent = post.reading_time + " 分钟";
    meta.appendChild(reading);
    body.appendChild(meta);

    var title = doc.createElement("h3");
    title.className = "entry__title";
    var link = doc.createElement("a");
    link.href = "/post/" + encodeURIComponent(post.slug);
    link.appendChild(highlight(post.title, query));
    title.appendChild(link);
    body.appendChild(title);

    var teaser = post.snippet || post.summary;
    if (teaser) {
      var summary = doc.createElement("p");
      summary.className = "entry__summary";
      summary.appendChild(highlight(teaser, query));
      body.appendChild(summary);
    }

    if (post.tags) {
      var foot = doc.createElement("div");
      foot.className = "entry__foot";
      var list = doc.createElement("ul");
      list.className = "chips";
      post.tags.split(",").forEach(function (tag) {
        var name = tag.trim();
        if (!name) {
          return;
        }
        var item = doc.createElement("li");
        var chip = doc.createElement("a");
        chip.className = "chip";
        chip.href = "/tag/" + encodeURIComponent(name);
        chip.textContent = name;
        item.appendChild(chip);
        list.appendChild(item);
      });
      foot.appendChild(list);
      body.appendChild(foot);
    }

    article.appendChild(body);

    if (post.cover_url) {
      var media = doc.createElement("a");
      media.className = "entry__media";
      media.href = "/post/" + encodeURIComponent(post.slug);
      media.tabIndex = -1;
      media.setAttribute("aria-hidden", "true");
      var image = doc.createElement("img");
      image.src = post.cover_url;
      image.alt = "";
      image.loading = "lazy";
      media.appendChild(image);
      article.appendChild(media);
    }
    return article;
  }

  var searchForm = $("form[data-instant-search]");
  if (searchForm) {
    var searchInput = $("#search-q");
    var searchResults = $("#search-results");
    var searchStatus = $("#search-status");
    var searchEmpty = $("#search-empty");
    var searchIdle = $("#search-idle");
    var searchTimer = null;
    var lastQuery = null;
    var requestSeq = 0;

    var runSearch = function () {
      var query = (searchInput.value || "").trim();
      if (query === lastQuery) {
        return;
      }
      lastQuery = query;
      if (!query) {
        window.location.href = "/search";
        return;
      }
      requestSeq += 1;
      var seq = requestSeq;

      fetch("/api/search?q=" + encodeURIComponent(query), {
        headers: { Accept: "application/json" },
      })
        .then(function (response) {
          return response.ok ? response.json() : Promise.reject(response.status);
        })
        .then(function (data) {
          if (seq !== requestSeq) {
            return;
          }
          var results = data.results || [];
          searchResults.innerHTML = "";
          if (results.length) {
            var list = doc.createElement("div");
            list.className = "entry-list";
            results.forEach(function (post) {
              list.appendChild(buildEntry(post, query));
            });
            searchResults.appendChild(list);
          }
          if (searchStatus) {
            searchStatus.textContent = results.length
              ? "找到 " + data.total + " 篇与「" + query + "」相关的文章"
              : "没有找到与「" + query + "」相关的文章";
          }
          if (searchEmpty) {
            searchEmpty.hidden = results.length > 0;
          }
          if (searchIdle) {
            searchIdle.hidden = true;
          }
          if (!results.length) {
            searchResults.innerHTML = "";
          }
          try {
            var url = new URL(window.location.href);
            url.searchParams.set("q", query);
            history.replaceState(null, "", url);
          } catch (error) {
            /* 忽略 URL 更新失败。 */
          }
        })
        .catch(function () {
          if (searchStatus) {
            searchStatus.textContent = "搜索出错了，请稍后重试。";
          }
        });
    };

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        window.clearTimeout(searchTimer);
        searchTimer = window.setTimeout(runSearch, 220);
      });
      searchInput.addEventListener("search", runSearch);
    }
    searchForm.addEventListener("submit", function (event) {
      event.preventDefault();
      runSearch();
    });
  }

  /* ------------------------------------------------------------ 9. 命令面板 */

  var cmdk = $("#cmdk");
  var cmdkInput = $("#cmdk-input");
  var cmdkResults = $("#cmdk-results");
  var cmdkHint = $("#cmdk-hint");
  var cmdkOpenButton = $("#cmdk-open");
  var cmdkCloseButton = $("#cmdk-close");
  // 关闭按钮上写着「ESC」，可模板给的可访问名是「关闭搜索」，二者对不上
  // （axe: label-content-name-mismatch，WCAG 2.5.3 要求名字里含可见文字）。
  // 名字里补上可见的按键名，让读屏念出来和眼睛看到的按键是同一件事；
  // 不能用「关闭搜索（Esc 键）」——括号里的内容在名字匹配时被剥掉，仍然对不上。
  if (cmdkCloseButton) {
    cmdkCloseButton.setAttribute("aria-label", "关闭搜索 Esc");
  }

  if (cmdk && typeof cmdk.showModal === "function") {
    var cmdkTimer = null;
    var cmdkSeq = 0;
    var cmdkItems = [];
    var cmdkCursor = -1;

    var cmdkSetCursor = function (index) {
      cmdkCursor = index;
      cmdkItems.forEach(function (node, position) {
        var active = position === index;
        node.classList.toggle("is-cursor", active);
        node.setAttribute("aria-selected", active ? "true" : "false");
      });
      var node = cmdkItems[index];
      if (node) {
        cmdkInput.setAttribute("aria-activedescendant", node.id);
        if (node.scrollIntoView) {
          node.scrollIntoView({ block: "nearest" });
        }
      } else {
        cmdkInput.removeAttribute("aria-activedescendant");
      }
    };

    // 命令面板的骨架是 listbox + option：option 的 required parent 必须是 listbox，
    // 可 <ul role="listbox"> 下面还垫着一层 <li>，这层既不是 option 也不是 group，
    // 于是 axe 同时报 aria-required-children（listbox 里混进了非 option 孩子）
    // 和 aria-required-parent（option 的父节点不是 listbox）。
    // 让 <li> 退出无障碍树（role=presentation）改动面最小：它纯粹是排版包裹层，
    // 全局样式已经 li{list-style:none}、也没有 .cmdk__results > li 的选择器，
    // 所以无障碍树树形变了，视觉、Tab 顺序、↑↓ 与 aria-activedescendant 全不受影响。
    // 空态另当别论：那时没有任何 option，留着 listbox 壳子等于「listbox 没孩子」，
    // 所以要连容器的 role 一起撤掉，并把 aria-expanded 同步成 false。
    var cmdkSetListRole = function (hasOptions) {
      if (hasOptions) {
        cmdkResults.setAttribute("role", "listbox");
        cmdkInput.setAttribute("aria-expanded", "true");
      } else {
        cmdkResults.removeAttribute("role");
        cmdkInput.setAttribute("aria-expanded", "false");
      }
    };

    var cmdkRender = function (results, query) {
      cmdkResults.innerHTML = "";
      cmdkItems = [];
      cmdkCursor = -1;

      if (!query) {
        cmdkSetListRole(false);
        var tip = doc.createElement("li");
        tip.className = "cmdk__empty";
        tip.textContent = "试试输入「FastAPI」「随笔」「读书」";
        cmdkResults.appendChild(tip);
        if (cmdkHint) {
          cmdkHint.textContent = "输入关键词即时检索；回车查看完整结果。";
        }
        return;
      }

      if (!results.length) {
        cmdkSetListRole(false);
        var none = doc.createElement("li");
        none.className = "cmdk__empty";
        none.textContent = "没有找到与「" + query + "」相关的文章";
        cmdkResults.appendChild(none);
        if (cmdkHint) {
          cmdkHint.textContent = "换个关键词，或回车进入搜索页。";
        }
        return;
      }

      cmdkSetListRole(true);
      results.forEach(function (post, index) {
        var item = doc.createElement("li");
        item.setAttribute("role", "presentation");
        var link = doc.createElement("a");
        link.className = "cmdk__item";
        link.href = "/post/" + encodeURIComponent(post.slug);
        link.id = "cmdk-opt-" + index;
        link.setAttribute("role", "option");
        link.setAttribute("aria-selected", "false");

        var title = doc.createElement("span");
        title.className = "cmdk__item-title";
        title.appendChild(highlight(post.title, query));
        link.appendChild(title);

        var meta = doc.createElement("span");
        meta.className = "cmdk__item-meta";
        var pieces = [];
        if (post.published_at) {
          var date = new Date(post.published_at);
          if (!isNaN(date.getTime())) {
            pieces.push(
              date.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" })
            );
          }
        }
        if (post.tags) {
          pieces.push(post.tags.split(",").slice(0, 3).join(" · "));
        }
        meta.textContent = pieces.join(" · ");
        if (post.snippet) {
          var excerpt = doc.createElement("span");
          excerpt.className = "cmdk__item-snippet";
          excerpt.appendChild(highlight(post.snippet, query));
          link.appendChild(excerpt);
        }
        link.appendChild(meta);

        item.appendChild(link);
        cmdkResults.appendChild(item);
        cmdkItems.push(link);
      });

      if (cmdkHint) {
        cmdkHint.textContent = "共 " + results.length + " 条结果（最多显示 20 条）。";
      }
      cmdkSetCursor(0);
    };

    var cmdkSearch = function () {
      var query = (cmdkInput.value || "").trim();
      if (!query) {
        cmdkRender([], "");
        return;
      }
      cmdkSeq += 1;
      var seq = cmdkSeq;
      fetch("/api/search?q=" + encodeURIComponent(query), {
        headers: { Accept: "application/json" },
      })
        .then(function (response) {
          return response.ok ? response.json() : Promise.reject(response.status);
        })
        .then(function (data) {
          if (seq === cmdkSeq) {
            cmdkRender(data.results || [], query);
          }
        })
        .catch(function () {
          if (seq === cmdkSeq && cmdkHint) {
            cmdkHint.textContent = "搜索出错了，请稍后重试。";
          }
        });
    };

    // 原生 <dialog> 的 Esc 走浏览器自己的关闭路径，不经过 closeCmdk：
    // 焦点、is-open、列表语义都留不下来，所以统一在 close 事件里收尾。
    var cmdkReturnFocus = null;

    var openCmdk = function (prefill) {
      cmdkReturnFocus = document.activeElement;
      if (typeof cmdk.showModal === "function" && !cmdk.open) {
        cmdk.showModal();
      }
      cmdk.classList.add("is-open");
      if (typeof prefill === "string" && prefill) {
        cmdkInput.value = prefill;
      }
      cmdkInput.focus();
      cmdkInput.select();
      if (cmdkInput.value.trim()) {
        cmdkSearch();
      } else {
        cmdkRender([], "");
      }
    };

    var closeCmdk = function () {
      if (cmdk.open) {
        cmdk.close();
      }
      cmdk.classList.remove("is-open");
    };

    cmdk.addEventListener("close", function () {
      cmdk.classList.remove("is-open");
      cmdkSetListRole(false);
      if (cmdkReturnFocus && typeof cmdkReturnFocus.focus === "function") {
        cmdkReturnFocus.focus();
      }
      cmdkReturnFocus = null;
    });

    if (cmdkOpenButton) {
      cmdkOpenButton.addEventListener("click", function () {
        openCmdk("");
      });
    }

    if (cmdkCloseButton) {
      cmdkCloseButton.addEventListener("click", closeCmdk);
    }

    cmdk.addEventListener("click", function (event) {
      if (event.target === cmdk) {
        closeCmdk();
      }
    });

    cmdkInput.addEventListener("input", function () {
      window.clearTimeout(cmdkTimer);
      cmdkTimer = window.setTimeout(cmdkSearch, 180);
    });

    cmdk.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (cmdkItems.length) {
          cmdkSetCursor((cmdkCursor + 1) % cmdkItems.length);
        }
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        if (cmdkItems.length) {
          cmdkSetCursor((cmdkCursor - 1 + cmdkItems.length) % cmdkItems.length);
        }
      } else if (event.key === "Enter") {
        var target = cmdkItems[cmdkCursor];
        var query = (cmdkInput.value || "").trim();
        if (target && query) {
          event.preventDefault();
          window.location.href = target.href;
        } else if (query) {
          event.preventDefault();
          window.location.href = "/search?q=" + encodeURIComponent(query);
        }
      }
    });

    doc.addEventListener("keydown", function (event) {
      var tag = (event.target && event.target.tagName) || "";
      var typing =
        tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" ||
        (event.target && event.target.isContentEditable);

      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openCmdk("");
        return;
      }
      if (event.key === "/" && !typing && !cmdk.open) {
        event.preventDefault();
        openCmdk("");
      }
    });
  }
})();
