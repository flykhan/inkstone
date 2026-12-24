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
  var SKINS = ["ink", "nes", "island"];
  var THEME_COLORS = {
    ink: { light: "#fbf9f5", dark: "#131210" },
    nes: { light: "#f2efe4", dark: "#14161c" },
    island: { light: "#f8f8f0", dark: "#241f1a" },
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

  function defaultSkin() {
    var value = root.getAttribute("data-default-skin");
    return SKINS.indexOf(value) !== -1 ? value : "ink";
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
    $$(".js-skin-option").forEach(function (button) {
      button.setAttribute("aria-pressed", button.getAttribute("data-skin-value") === skin ? "true" : "false");
    });
    $$(".js-theme-option").forEach(function (button) {
      button.setAttribute("aria-pressed", button.getAttribute("data-theme-value") === themeMode ? "true" : "false");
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

  applySkin(readStoredSkin() || defaultSkin(), { persist: false });
  applyTheme(readStoredTheme() || systemTheme(), { persist: false });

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

    if (headings.length === 0) {
      var empty = doc.createElement("li");
      empty.className = "toc__empty";
      empty.textContent = "本文暂无小节";
      tocList.appendChild(empty);
      var tocNav = $("#post-toc");
      if (tocNav) {
        tocNav.hidden = true;
      }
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
          entry.link.parentElement.classList.toggle("is-active", entry === active);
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
