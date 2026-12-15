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

  function readStoredTheme() {
    try {
      var value = window.localStorage.getItem("theme");
      return value === "dark" || value === "light" ? value : null;
    } catch (error) {
      return null;
    }
  }

  function systemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function persistTheme(theme) {
    try {
      window.localStorage.setItem("theme", theme);
    } catch (error) {
      /* 隐私模式下写入失败，忽略即可。 */
    }
  }

  function applyTheme(theme, options) {
    var settings = options || {};
    root.setAttribute("data-theme", theme);
    root.style.colorScheme = theme;
    if (settings.persist) {
      persistTheme(theme);
    }

    var meta = doc.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute("content", theme === "dark" ? "#131210" : "#fbf9f5");
    }

    $$("#theme-toggle").forEach(function (button) {
      var label = theme === "dark" ? "切换到浅色模式" : "切换到深色模式";
      button.setAttribute("aria-label", label);
      button.setAttribute("title", label);
      button.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
    });
  }

  applyTheme(readStoredTheme() || systemTheme(), { persist: false });

  $$("#theme-toggle").forEach(function (button) {
    button.addEventListener("click", function () {
      applyTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark", {
        persist: true,
      });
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

  /* --------------------------------------------------- 3. 返回顶部 / 阅读进度 */

  var toTop = $("#to-top");
  if (toTop) {
    var updateToTop = function () {
      var visible = (window.scrollY || window.pageYOffset || 0) > 560;
      toTop.classList.toggle("is-visible", visible);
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

    var checkScroll = function () {
      shell.classList.toggle("is-scrollable", pre.scrollWidth - pre.clientWidth > 4);
    };
    checkScroll();
    window.addEventListener("resize", checkScroll);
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

    var cmdkRender = function (results, query) {
      cmdkResults.innerHTML = "";
      cmdkItems = [];
      cmdkCursor = -1;

      if (!query) {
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
        var none = doc.createElement("li");
        none.className = "cmdk__empty";
        none.textContent = "没有找到与「" + query + "」相关的文章";
        cmdkResults.appendChild(none);
        if (cmdkHint) {
          cmdkHint.textContent = "换个关键词，或回车进入搜索页。";
        }
        return;
      }

      results.forEach(function (post, index) {
        var item = doc.createElement("li");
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

    var openCmdk = function (prefill) {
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
