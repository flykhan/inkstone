/* 「砚边」关于页 · 贡献热力图的交互脚本 — 原生 JS，无依赖。
 *
 * 只做两件事，都是「局部刷新」：
 *   1. 点年份 → 只重绘热力图（月份标签 / 格子 / 标题里的「N 次更新」），
 *      页面其余部分不动、滚动位置不变；
 *   2. 点某一天 → 在热力图下面列出那天的文章（标题 + 链接 + 阅读时长 + 标签），
 *      再点同一天收起（toggle）。
 *
 * 为什么脚本单独放一个文件、不写进 app.js：
 *   app.js 是全站共用的（每个页面都加载），而这段交互只有 /about 用得上。
 *   塞进去等于让所有页面为「只有一页会跑」的代码买单；单独一个文件还能按页引入，
 *   并靠 ?v={{ asset_version }} 吃到 main.py 里那份永久缓存。
 *
 * 渐进式增强的分工（重要）：
 *   服务端渲染出来的热力图是「禁用 JS 也能用」的静态结构 —— 年份是货真价实的
 *   <a href="/about?year=2026">，格子是带 title 的 <span>。脚本加载之后才把格子
 *   升级成 <button>、并接管年份链接的点击（upgradeSsrGrid / bindEvents）。
 *   所以把脚本拦掉（404 / CSP / 语法错误）时，点年份仍然是整页跳转、服务端照
 *   ?year= 渲染出那一年的图 —— 退回「整页刷新」的旧行为，不会白屏、不会没反应。
 */
(function () {
  "use strict";

  var section = document.querySelector("[data-heatmap]");
  // 这段脚本只该在关于页被引入；万一以后被别的页面误引，安静地什么都不做。
  if (!section) {
    return;
  }

  var doc = document;
  var title = section.querySelector("[data-heatmap-title]");
  var months = section.querySelector("[data-heatmap-months]");
  var grid = section.querySelector("[data-heatmap-grid]");
  var status = section.querySelector("[data-heatmap-status]");
  var dayBox = section.querySelector("[data-heatmap-day]");
  var DAY_ID = (dayBox && dayBox.id) || "heatmap-day";
  // 格子 title 里那句「2026年12月11日 · 1 篇」后面补的半句，让读屏器知道
  // 这个按钮是干什么的（按钮本身没有可见文字，只有颜色和日期）。
  var CELL_HINT = "，查看这天的更新";

  // 一天 = 86400000 毫秒。日期运算全部走 UTC（Date.UTC / getUTC*），
  // 不用本地时间：本地时区遇到夏令时，加 24 小时可能落到前一天的 23 点，
  // 于是「第 i 格是哪天」会差一天 —— 而这张图错一天就是数据错。
  var DAY_MS = 86400000;

  // 两次请求各记各的序号：换年份和点格子可能同时进行，
  // 共用一个序号会让「先点的年份」被「后点的格子」取消掉。
  var calendarSeq = 0;
  var daySeq = 0;
  var openDate = null; // 当前展开的是哪天；null = 收起
  var statusTimer = 0; // 加载提示的延迟计时器（避免本地请求快得只剩一闪）

  // ---------------------------------------------------------------- 小工具

  // 从事件目标往上找第一个匹配选择器的祖先（含自己），摸到热力图边界就停。
  // 不用 Element.closest()：一是兼容还活着的旧内核，二是顺手把命中范围
  // 限制在热力图内部 —— 页面上别处就算有同名属性也不会被误伤。
  function upTo(node, selector) {
    while (node && node !== section) {
      if (node.nodeType === 1 && node.matches && node.matches(selector)) {
        return node;
      }
      node = node.parentNode;
    }
    return null;
  }

  function prefersReducedMotion() {
    return !!(
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  // "2026-01-06" → UTC 毫秒。解析失败返回 NaN，由调用方判空。
  function parseDay(text) {
    var parts = String(text || "").split("-");
    if (parts.length !== 3) {
      return NaN;
    }
    return Date.UTC(
      parseInt(parts[0], 10),
      parseInt(parts[1], 10) - 1,
      parseInt(parts[2], 10)
    );
  }

  // UTC 毫秒 → "2026-01-06"（补零，与接口里 date 的写法一致）。
  function formatDay(stamp) {
    var moment = new Date(stamp);
    var month = moment.getUTCMonth() + 1;
    var day = moment.getUTCDate();
    return (
      moment.getUTCFullYear() +
      "-" +
      (month < 10 ? "0" : "") +
      month +
      "-" +
      (day < 10 ? "0" : "") +
      day
    );
  }

  function liveCells() {
    return Array.prototype.slice.call(
      grid.querySelectorAll("button.heatmap__cell")
    );
  }

  // ---------------------------------------------------------------- 状态行

  function showStatus(text, isError, onRetry) {
    window.clearTimeout(statusTimer);
    status.textContent = "";
    status.hidden = false;
    status.classList.toggle("is-error", !!isError);
    status.appendChild(doc.createTextNode(text));
    if (onRetry) {
      // 错误态给一条「重试」：只提示「加载失败」而不给出口，读者能做的
      // 只有刷新整页 —— 那恰好是我们想避免的那件事。
      var retry = doc.createElement("button");
      retry.type = "button";
      retry.className = "heatmap__retry";
      retry.textContent = "重试";
      retry.addEventListener("click", function () {
        onRetry();
      });
      status.appendChild(doc.createTextNode(" "));
      status.appendChild(retry);
    }
  }

  // 加载提示延迟 200ms 才出现：本地/同机房请求常常几十毫秒就回来了，
  // 立刻显示会让状态行「闪一下字」，比不显示更吵。
  function showStatusSoon(text) {
    window.clearTimeout(statusTimer);
    statusTimer = window.setTimeout(function () {
      showStatus(text);
    }, 200);
  }

  function clearStatus() {
    window.clearTimeout(statusTimer);
    status.hidden = true;
    status.textContent = "";
    status.classList.remove("is-error");
  }

  // ---------------------------------------------------------------- 格子

  // 一个可点的格子。服务端渲染的是 <span>，这里统一产出 <button>：
  // 原生按钮自带键盘激活（Enter / 空格）、焦点管理与读屏器语义，
  // 不用自己补 role="button" + keydown 那一套。
  function makeButton(day) {
    var button = doc.createElement("button");
    button.type = "button";
    button.className = "heatmap__cell heatmap__cell--" + (day.level || 0);
    button.setAttribute("data-date", day.date);
    button.setAttribute("title", day.label || "");
    // title 已经能当按钮的无障碍名字，但那只念日期与篇数，说不清「点了会怎样」。
    button.setAttribute("aria-label", (day.label || day.date) + CELL_HINT);
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-controls", DAY_ID);
    // 漫游 tabindex：整张图在 Tab 序列里只占一个位置，方向键在格子里走。
    // 365 个格子若每个都能 Tab 到，键盘用户得按 365 次才走得出去。
    button.setAttribute("tabindex", "-1");
    return button;
  }

  function blankCell() {
    var span = doc.createElement("span");
    span.className = "heatmap__cell is-blank";
    return span;
  }

  // 把服务端渲染好的 <span> 格子升级成 <button>。
  //
  // 为什么日期靠算而不是靠 data-date：整张网格是「从周日到周六」连续的一段日子，
  // 第 i 格 = 网格首日 + i 天（补白格也算在内，因为它们在 DOM 里同样占一格）。
  // 给 371 个格子每个都写一遍 data-date，HTML 会白白胖一截；而网格首日的日期
  // 模板已经用 data-start 写在容器上了，一次就够。
  function upgradeSsrGrid() {
    var start = parseDay(grid.getAttribute("data-start"));
    if (isNaN(start)) {
      return;
    }
    var cells = Array.prototype.slice.call(grid.children);
    for (var i = 0; i < cells.length; i++) {
      var cell = cells[i];
      if (cell.classList.contains("is-blank")) {
        continue;
      }
      var level = /heatmap__cell--(\d+)/.exec(cell.className);
      grid.replaceChild(
        makeButton({
          date: formatDay(start + i * DAY_MS),
          level: level ? parseInt(level[1], 10) : 0,
          label: cell.getAttribute("title") || "",
        }),
        cell
      );
    }
    // 服务端给整张图挂的是 role="img"（禁用 JS 时它就是一张图，读屏器念一句
    // 「2026年01月01日 – …，共 3 次更新」就够了）。格子一旦变成可点的按钮，
    // role="img" 会把子元素全部当装饰 —— 按钮在无障碍树里直接消失。所以这里
    // 换成 group：总览仍由 aria-label 念出来，每个格子各自有名字。
    grid.setAttribute("role", "group");
    resetTabStop();
  }

  function resetTabStop() {
    var cells = liveCells();
    for (var i = 0; i < cells.length; i++) {
      cells[i].setAttribute("tabindex", i === 0 ? "0" : "-1");
    }
  }

  function focusCell(node) {
    var cells = liveCells();
    for (var i = 0; i < cells.length; i++) {
      cells[i].setAttribute("tabindex", cells[i] === node ? "0" : "-1");
    }
    node.focus();
  }

  function markExpanded(active) {
    var cells = liveCells();
    for (var i = 0; i < cells.length; i++) {
      cells[i].setAttribute(
        "aria-expanded",
        cells[i] === active ? "true" : "false"
      );
    }
  }

  // ---------------------------------------------------------------- 年份切换

  function markYear(year) {
    var links = section.querySelectorAll("[data-heatmap-year]");
    for (var i = 0; i < links.length; i++) {
      var value = links[i].getAttribute("data-year");
      // data-year 为空串 = 「最近 52 周」，对应服务端 year=None。
      var current = value === "" ? !year : String(year) === value;
      links[i].classList.toggle("is-current", current);
      if (current) {
        links[i].setAttribute("aria-current", "true");
      } else {
        links[i].removeAttribute("aria-current");
      }
    }
  }

  function syncUrl(year) {
    try {
      var url = new URL(window.location.href);
      if (year) {
        url.searchParams.set("year", String(year));
      } else {
        url.searchParams.delete("year");
      }
      // 为什么用 replaceState 而不是 pushState：换年份是「同一个视图换了个过滤
      // 条件」，不是一次导航。用 pushState 会让浏览器后退键变成「回到上一个
      // 年份」—— 读者按后退是想离开关于页，结果在年份之间来回跳，得按好几次
      // 才走得掉。更糟的是本页没有监听 popstate：一旦留下历史条目，URL 会退回
      // 上一个年份而画面还停在新年份，地址栏和画面对不上。
      // 同一类「过滤条件」的写法在 app.js 的即时搜索里也是 replaceState（改 ?q=），
      // 这里保持一致。
      history.replaceState(null, "", url);
    } catch (error) {
      /* 地址栏更新失败不影响功能：图已经换好了。 */
    }
  }

  // 重绘完一年之后，把原来展开的那天接回去：这天还在新网格里的就保持展开
  // （读者只是换了个年份看看，没必要把他的阅读位置收走），不在了就收起。
  function restoreOpenDay() {
    if (!openDate) {
      return;
    }
    var button = grid.querySelector(
      'button.heatmap__cell[data-date="' + openDate + '"]'
    );
    if (!button) {
      collapseDay();
      return;
    }
    markExpanded(button);
  }

  function renderCalendar(data) {
    if (title) {
      title.textContent = data.title || "";
    }
    grid.setAttribute(
      "aria-label",
      (data.range_label || "") + "，共 " + data.total + " 次更新"
    );
    grid.setAttribute(
      "data-start",
      data.weeks && data.weeks.length ? data.weeks[0][0].date : ""
    );

    if (months) {
      months.style.gridTemplateColumns =
        "repeat(" + (data.weeks || []).length + ", var(--heatmap-cell))";
      months.textContent = "";
      (data.months || []).forEach(function (month) {
        var label = doc.createElement("span");
        label.style.gridColumn = String(month.col + 1);
        label.textContent = month.label;
        months.appendChild(label);
      });
    }

    var fragment = doc.createDocumentFragment();
    (data.weeks || []).forEach(function (week) {
      week.forEach(function (day) {
        fragment.appendChild(
          day.blank
            ? blankCell()
            : makeButton({
                date: day.date,
                level: day.level,
                label: day.label,
              })
        );
      });
    });
    grid.textContent = "";
    grid.appendChild(fragment);

    markYear(data.year);
    syncUrl(data.year);
    resetTabStop();
    restoreOpenDay();
  }

  function loadCalendar(year) {
    calendarSeq += 1;
    var ticket = calendarSeq;
    section.setAttribute("aria-busy", "true");
    showStatusSoon(
      year ? "正在加载 " + year + " 年的数据…" : "正在加载最近 52 周的数据…"
    );

    var query = year ? "?year=" + encodeURIComponent(year) : "";
    fetch("/api/about/calendar" + query, {
      headers: { Accept: "application/json" },
    })
      .then(function (response) {
        return response.ok
          ? response.json()
          : Promise.reject(new Error("HTTP " + response.status));
      })
      .then(function (data) {
        // 期间又点过别的年份：这次的响应已经过期，丢掉（否则两张图会互相覆盖，
        // 谁后回来谁赢，读者会看到图「跳回」上一个年份）。
        if (ticket !== calendarSeq) {
          return;
        }
        clearStatus();
        section.removeAttribute("aria-busy");
        renderCalendar(data);
      })
      .catch(function () {
        if (ticket !== calendarSeq) {
          return;
        }
        section.removeAttribute("aria-busy");
        // 失败时旧图原样留着（不把页面弄空），只把错误说清楚 + 给重试。
        showStatus("年份数据加载失败，请检查网络后重试。", true, function () {
          loadCalendar(year);
        });
      });
  }

  // ---------------------------------------------------------------- 某天文章

  function dayItem(post) {
    var item = doc.createElement("li");
    item.className = "heatmap__day-item";

    var link = doc.createElement("a");
    link.className = "heatmap__day-link";
    // 链接由服务端给（复用 _post_url，与模板里的 /post/{{ slug|urlencode }} 同源），
    // 前端不自己拼 —— slug 里的中文与空格要转义，拼错了就是 404。
    link.href = post.url;
    link.textContent = post.title;
    item.appendChild(link);

    var meta = doc.createElement("p");
    meta.className = "heatmap__day-meta";

    var time = doc.createElement("span");
    time.textContent = post.reading_time + " 分钟";
    meta.appendChild(time);

    (post.tags || []).forEach(function (tag) {
      var chip = doc.createElement("span");
      chip.className = "heatmap__day-tag";
      chip.textContent = tag;
      meta.appendChild(chip);
    });

    item.appendChild(meta);
    return item;
  }

  // 展开后如果整块都在视口外（窄屏上点最右边一列的格子就会这样），
  // 读者会以为「点了没反应」。只在真的看不见时才滚，且只滚到刚好露出来。
  function revealDay() {
    var rect = dayBox.getBoundingClientRect();
    if (rect.top <= window.innerHeight && rect.bottom >= 0) {
      return;
    }
    var top = window.pageYOffset + rect.top - 16;
    if (prefersReducedMotion() || !window.scrollTo) {
      window.scrollTo(0, top);
      return;
    }
    try {
      window.scrollTo({ top: top, behavior: "smooth" });
    } catch (error) {
      // 老内核把对象参数当成 true（对齐到顶部）也不影响正确性，这里不折腾。
      window.scrollTo(0, top);
    }
  }

  function renderDay(data) {
    dayBox.textContent = "";

    var head = doc.createElement("div");
    head.className = "heatmap__day-head";

    var heading = doc.createElement("h3");
    heading.className = "heatmap__day-title";
    heading.textContent = data.label || data.date;
    head.appendChild(heading);

    var close = doc.createElement("button");
    close.type = "button";
    close.className = "heatmap__day-close";
    close.textContent = "收起";
    close.addEventListener("click", function () {
      collapseDay();
    });
    head.appendChild(close);

    dayBox.appendChild(head);

    if (!data.count) {
      // 空状态而不是「不可点」：格子是一格一格均匀铺开的，只有部分能点会让
      // 读者去猜哪些能点；而明确回一句「这天没有更新」，能顺带回答
      // 「我是不是看错日子了」这个真实疑问。
      var empty = doc.createElement("p");
      empty.className = "heatmap__day-empty";
      empty.textContent = "这天没有更新。";
      dayBox.appendChild(empty);
    } else {
      var list = doc.createElement("ul");
      list.className = "heatmap__day-list";
      (data.posts || []).forEach(function (post) {
        list.appendChild(dayItem(post));
      });
      dayBox.appendChild(list);
    }

    dayBox.hidden = false;
    dayBox.classList.add("is-open");
    revealDay();
  }

  function loadDay(dateText) {
    daySeq += 1;
    var ticket = daySeq;
    showStatusSoon("正在加载这天的文章…");

    fetch("/api/about/day?date=" + encodeURIComponent(dateText), {
      headers: { Accept: "application/json" },
    })
      .then(function (response) {
        return response.ok
          ? response.json()
          : Promise.reject(new Error("HTTP " + response.status));
      })
      .then(function (data) {
        if (ticket !== daySeq) {
          return;
        }
        clearStatus();
        renderDay(data);
      })
      .catch(function () {
        if (ticket !== daySeq) {
          return;
        }
        showStatus("这天的文章加载失败，请稍后重试。", true, function () {
          loadDay(dateText);
        });
      });
  }

  function collapseDay() {
    // 先把在途的请求作废：否则「收起」之后响应回来，列表又自己冒出来。
    daySeq += 1;
    openDate = null;
    dayBox.hidden = true;
    dayBox.classList.remove("is-open");
    dayBox.textContent = "";
    markExpanded(null);
  }

  function toggleDay(dateText, button) {
    if (openDate === dateText) {
      collapseDay();
      return;
    }
    openDate = dateText;
    markExpanded(button);
    loadDay(dateText);
  }

  // ---------------------------------------------------------------- 事件

  function onGridClick(event) {
    var button = upTo(event.target, "button.heatmap__cell");
    if (!button) {
      return;
    }
    var dateText = button.getAttribute("data-date");
    if (!dateText) {
      return;
    }
    toggleDay(dateText, button);
  }

  // 方向键在格子里走：左右 = 上一周 / 下一周（±7 天），上下 = 前一天 / 后一天。
  // 网格是「列优先」排的（一列一周、一行一周中的一天），所以视觉上的左右
  // 正好是 DOM 顺序上的 ±7。
  function onGridKeydown(event) {
    var button = upTo(event.target, "button.heatmap__cell");
    if (!button) {
      return;
    }
    var cells = liveCells();
    var index = cells.indexOf(button);
    if (index < 0) {
      return;
    }

    var step = 0;
    if (event.key === "ArrowRight") {
      step = 7;
    } else if (event.key === "ArrowLeft") {
      step = -7;
    } else if (event.key === "ArrowDown") {
      step = 1;
    } else if (event.key === "ArrowUp") {
      step = -1;
    } else if (event.key === "Home") {
      event.preventDefault();
      focusCell(cells[0]);
      return;
    } else if (event.key === "End") {
      event.preventDefault();
      focusCell(cells[cells.length - 1]);
      return;
    } else {
      return;
    }

    // 走到边缘就停住，不循环：循环会让「上下左右」变成迷宫，
    // 读者按了几下之后根本不知道自己在哪。
    var next = cells[index + step];
    if (!next) {
      return;
    }
    event.preventDefault();
    focusCell(next);
  }

  function onYearClick(event) {
    var link = upTo(event.target, "[data-heatmap-year]");
    if (!link) {
      return;
    }
    // 拦下默认行为，改成 fetch + 只重绘热力图。这一行就是「局部刷新」的开关：
    // 脚本没跑起来时浏览器走的是链接本来的行为（整页跳到 /about?year=2026），
    // 服务端照常渲染那一年的图 —— 无 JS 降级就靠它。
    event.preventDefault();
    var value = link.getAttribute("data-year");
    loadCalendar(value ? parseInt(value, 10) : null);
  }

  function bindEvents() {
    grid.addEventListener("click", onGridClick);
    grid.addEventListener("keydown", onGridKeydown);
    section.addEventListener("click", onYearClick);
  }

  upgradeSsrGrid();
  bindEvents();
})();
