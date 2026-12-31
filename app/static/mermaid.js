/* 「砚边」mermaid 图表按需渲染 — 原生 JS，无第三方依赖。
 *
 * 职责：把服务端输出的 <div class="mermaid">源码</div> 画成 SVG。
 *
 * 为什么单独一个文件而不是塞进 app.js：
 *   mermaid 本体 3.5 MB（gzip 后约 957 KB），只有「页面上真的有图表」时才需要。
 *   这里先查 DOM、有图才把渲染库拉下来 —— 列表页、标签页、归档页这些没有
 *   图表的页面，一个字节都不会下载。app.js 是经典脚本，把这段逻辑塞进去虽然
 *   也能动态插 <script>，但会让一个 2237 行的文件多一个「只有少数页面才走」的分支。
 *
 * 为什么是经典脚本而不是 ESM：
 *   mermaid 官方 npm 包里的 ESM 版（dist/mermaid.esm.min.mjs + dist/chunks/
 *   下的 206 个 chunk，合计 17 MB）本身渲染是对的，但把它用 esbuild 重新打成
 *   单文件后会**串图**：同一个 run() 里第二张图会拿到第一张图的 SVG（实测
 *   flowchart 源码渲染出了 sequenceDiagram 的图，见
 *   app/static/vendor/mermaid/README.md 的「踩坑记录」）。官方预编译的单文件
 *   IIFE（dist/mermaid.min.js）没有这个问题，所以直接用官方产物，不再自己打包。
 *   代价是加载方式从 import() 变成注入 <script>，对页面无差别。
 *
 * 状态机（属性挂在图形容器上，app/static/style.css 的「16c. mermaid 图表」
 * 段按它分两套外观）：
 *   data-mermaid 缺失        → 源码态：容器按代码块排版，读者看得到源码
 *   data-mermaid="rendered"  → mermaid 已画出 SVG，容器只留排版职责
 *   data-mermaid="error"     → 画图抛错，还原源码并给一条提示
 *
 * 主题跟随：mermaid 的 theme 与 themeVariables 从当前 <html> 上的
 * data-theme / data-skin 现算（见 readConfig）。切换主题或皮肤时
 * MutationObserver 会重画一遍，图表跟正文一起换色。
 */

// mermaid 单文件 IIFE 的位置，见 app/static/vendor/mermaid/README.md。
// 故意不缀 ?v=<asset_version>：那个版本号随进程启动变化，缀上去等于让 3.5 MB
// 在每次重启后重新下载一遍；不缀则走静态资源的 1 天 max-age + ETag 再验证
// （CachedStaticFiles 会回 304，代价只有一个请求头）。升级 mermaid 覆盖文件后
// 最迟一天全站生效，这个折中比「每次重启重下 3.5 MB」划算。
const BUNDLE_URL = "/static/vendor/mermaid/mermaid.min.js";

// 与 app/markdown_render.py 的 MERMAID_CLASS、style.css 的 .mermaid 三处一致。
const DIAGRAM_SELECTOR = ".mermaid";
// mermaid.run() 会给节点打 data-processed，那是它的内部标记，重画前必须清掉
// （否则 run() 会直接跳过这个节点）。我们自己的状态用 STATE_ATTR 记。
const PROCESSED_ATTR = "data-processed";
const STATE_ATTR = "data-mermaid";

// 节点 → 原始源码。mermaid 画完会把容器的 innerHTML 换成 SVG，
// 原始源码只能靠这里留存（主题切换后要重画、画坏了要还原）。
const sources = new Map();

let mermaidLoading = null;
let rerenderTimer = 0;
// 渲染串行链：保证任何时刻只有一个 renderNodes 在跑（见 enqueueRender）。
let renderChain = Promise.resolve();

function cssVar(name) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name);
  return value ? value.trim() : "";
}

/** 按优先级取第一个有值的 CSS 变量（同名 token 在不同皮肤下可能缺省）。 */
function firstVar(names, fallback) {
  for (let index = 0; index < names.length; index += 1) {
    const value = cssVar(names[index]);
    if (value) {
      return value;
    }
  }
  return fallback;
}

/**
 * 从当前主题/皮肤算出 mermaid 的配置。
 *
 * theme 只用 mermaid 自带的 default / dark 两档（跟随站点的明/暗）；
 * 皮肤差异（纸墨 / NES / 海岛 / 终端）通过 themeVariables 传进去——
 * 这些值全部读站点已有的 CSS 变量，而 check_tokens.py 已经逐皮肤验过
 * --ink-2/--surface-2、--muted/--bg 这些组合的对比度，不需要在这里另配一套色。
 */
function readConfig() {
  const root = document.documentElement;
  const dark = root.getAttribute("data-theme") === "dark";
  const ink = cssVar("--ink");
  const surface = cssVar("--surface");
  const surface2 = cssVar("--surface-2");

  const themeVariables = {
    fontFamily: firstVar(["--font-sans"], ""),
    // 节点与底板：正文用的那套纸墨，保证节点里的字跟正文同色
    primaryColor: surface2 || undefined,
    primaryTextColor: ink || undefined,
    primaryBorderColor: firstVar(["--line-2"], ""),
    mainBkg: surface2 || undefined,
    nodeBorder: firstVar(["--line-2"], ""),
    textColor: ink || undefined,
    titleColor: ink || undefined,
    // 连线与边标签：--muted 在纸底上是达标的弱化色
    lineColor: cssVar("--muted") || undefined,
    edgeLabelBackground: surface || undefined,
    // 次级/三级节点、集群底板：交替用 accent-soft 与 surface，让图有层次
    secondaryColor: cssVar("--accent-soft") || undefined,
    tertiaryColor: surface || undefined,
    clusterBkg: surface || undefined,
    clusterBorder: firstVar(["--line-2"], ""),
    background: surface || undefined,
  };

  // undefined / 空串的键要删掉：mermaid 会把显式的 undefined 当成「用户配了这个
  // 变量」，反而盖掉它自己的默认值。
  Object.keys(themeVariables).forEach(function (key) {
    if (themeVariables[key] === "" || themeVariables[key] === undefined) {
      delete themeVariables[key];
    }
  });

  return {
    startOnLoad: false,
    // **必须开**。mermaid 的 id 生成器在默认模式下是
    //   next: () => Date.now()          （InitIDGenerator，非确定性分支）
    // 也就是裸毫秒时间戳、没有计数器：同一毫秒内渲染的两张图会拿到**完全相同的
    // id**。id 同时决定临时容器 id（`#d<id>`）和 SVG 内的 CSS 作用域
    // （`#mermaid-<id> { … }`），一旦撞车，几张图的临时容器互相覆盖，
    // 序列化出来的 SVG 就是几张图的内容拼在一起（实测重画时三张图共用一个
    // mermaid-1798617643321，内容合并成 actor=8 node=4 path=24 的一团）。
    // 首轮渲染不撞车纯属侥幸——图表解析冷启动，每张超过 1ms；重画时解析已预热，
    // 几张图会在同一毫秒内完成。开确定性 id 后每轮从 0 自增，轮内唯一。
    deterministicIds: true,
    // 文章来自受信任的管理员（见 markdown_render.py 的模块 docstring），但博客
    // 是公开页面，sanitization 保持 mermaid 的默认 strict：标签里的脚本、事件
    // 属性一律被清掉，不因为「作者可信」就放开。
    securityLevel: "strict",
    theme: dark ? "dark" : "default",
    themeVariables: themeVariables,
    // 图自适应容器宽度，超出时由容器横向滚动（见 style.css 的 .mermaid）。
    flowchart: { useMaxWidth: true },
    sequence: { useMaxWidth: true },
    gantt: { useMaxWidth: true },
    journey: { useMaxWidth: true },
    class: { useMaxWidth: true },
    state: { useMaxWidth: true },
    er: { useMaxWidth: true },
    pie: { useMaxWidth: true },
    quadrantChart: { useMaxWidth: true },
    mindmap: { useMaxWidth: true },
    timeline: { useMaxWidth: true },
    sankey: { useMaxWidth: true },
    gitGraph: { useMaxWidth: true },
  };
}

/** 动态注入官方 IIFE；加载失败时清掉缓存，下次（主题切换）可以再试。 */
function loadMermaid() {
  if (window.mermaid) {
    return Promise.resolve(window.mermaid);
  }
  if (!mermaidLoading) {
    mermaidLoading = new Promise(function (resolve, reject) {
      const script = document.createElement("script");
      script.src = BUNDLE_URL;
      script.async = true;
      script.onload = function () {
        if (!window.mermaid) {
          reject(new Error("mermaid.min.js 已加载但没有暴露 window.mermaid"));
          return;
        }
        // 抢在 window 的 load 事件之前关掉 mermaid 自己的自动渲染。
        //
        // 不关会怎样：mermaid 的 IIFE 在求值时注册了
        //   window.addEventListener("load", contentLoaded)
        // contentLoaded 的判断是「mermaid.startOnLoad && getConfig().startOnLoad」——
        // 前者是命名空间上的属性，默认 true，跟 initialize({startOnLoad:false})
        // 改的不是同一个值。本脚本是动态注入的，脚本执行完到我们调 initialize()
        // 之间有一个微任务间隙，此时 window load 可能正好触发，于是 mermaid 会
        // **自己再跑一遍 run()**，和我们这一轮并发。两个 run() 同时改同一批容器，
        // 渲染会串：第一张图拿到第二张图的 SVG、或者几张图的内容叠在一张里。
        // 实测就是这个现象（见 vendor/mermaid/README.md）。
        window.mermaid.startOnLoad = false;
        resolve(window.mermaid);
      };
      script.onerror = function () {
        reject(new Error("加载失败：" + BUNDLE_URL));
      };
      document.head.appendChild(script);
    }).catch(function (error) {
      // 失败不缓存 reject：主题切换时会再试一次（覆盖「升级瞬间 404」这类瞬时问题）。
      mermaidLoading = null;
      throw error;
    });
  }
  return mermaidLoading;
}

/** 把容器恢复成源码态（mermaid 画坏/画一半时用它回到可读状态）。 */
function restoreSource(node) {
  const source = sources.get(node);
  if (typeof source === "string") {
    // 用 textContent 赋值，浏览器会自己转义，不用手写 escapeHtml。
    node.textContent = source;
  }
  node.removeAttribute(PROCESSED_ATTR);
}

/**
 * 一次性把整批图画完。
 *
 * 为什么不一张一次 run()：run() 内部对每张图是 try/catch 收集错误的，
 * 某张图语法错只影响它自己，剩下的照常画（见 mermaid 的 runThrowsErrors）；
 * 而重复调用 run() 会各自新建 id 生成器，同一毫秒内两次调用会拿到相同的
 * mermaid id（InitIDGenerator 的非确定性分支就是 `() => Date.now()`），
 * 多张图的 SVG 会共用一套 CSS 选择器。一次性传 nodes 就没有这层风险。
 */
async function renderNodes(nodes) {
  let mermaid;
  try {
    mermaid = await loadMermaid();
  } catch (error) {
    // 整个 mermaid 都没加载起来（404 / 断网 / MIME 不对）：所有图退回源码态，
    // 页面其余部分照常可用。错误在这里就地处理，不往链上抛。
    console.error("[mermaid] 加载 mermaid.min.js 失败，图表以源码显示：", error);
    nodes.forEach(function (node) {
      node.setAttribute(STATE_ATTR, "error");
      restoreSource(node);
    });
    return;
  }
  mermaid.initialize(readConfig());

  // 先做语法预检。mermaid 对语法错误的图**不是抛异常**，而是渲染一张
  // 「Syntax error in text」的错误图，container 里照样长出 <svg>，
  // 光看有没有 svg 会把它误判成渲染成功。所以先 parse 一遍把坏图挑出来，
  // 只把合法的交给 run()——坏图保持源码态，读者至少看得到图怎么写的。
  const valid = [];
  for (let index = 0; index < nodes.length; index += 1) {
    const node = nodes[index];
    const source = sources.get(node) || "";
    try {
      await mermaid.parse(source);
      valid.push(node);
    } catch (error) {
      node.setAttribute(STATE_ATTR, "error");
      restoreSource(node);
      console.error(
        "[mermaid] " + (node.getAttribute("aria-label") || "图表") + " 语法错误：\n" + source + "\n",
        error
      );
    }
  }
  if (valid.length === 0) {
    return;
  }

  valid.forEach(function (node) {
    node.removeAttribute(PROCESSED_ATTR);
  });
  try {
    // suppressErrors: true —— 让 run() 不要在末尾把第一张图的错误再抛一次，
    // 错误由下面的逐节点判定处理（哪张坏了标哪张）。
    await mermaid.run({ nodes: valid, suppressErrors: true });
  } catch (error) {
    // 理论上 suppressErrors 之后不会走到这里，留着兜底。
    console.error("[mermaid] run() 异常：", error);
  }

  valid.forEach(function (node) {
    if (node.querySelector("svg")) {
      node.setAttribute(STATE_ATTR, "rendered");
      return;
    }
    // 语法过了但没画出 SVG（render 阶段才抛的错）：run() 在 render 前就给节点
    // 打了 data-processed，所以这里不能靠属性判断，只能看有没有真的长出 svg。
    node.setAttribute(STATE_ATTR, "error");
    restoreSource(node);
    console.error("[mermaid] " + (node.getAttribute("aria-label") || "图表") + " 渲染失败：", node);
  });
}

/** 主题/皮肤变了：清空重画。 */
function scheduleRerender() {
  if (!window.mermaid) {
    return; // 还没加载过 mermaid（说明页面本来没有图），什么都不用做
  }
  window.clearTimeout(rerenderTimer);
  rerenderTimer = window.setTimeout(function () {
    const nodes = Array.from(document.querySelectorAll(DIAGRAM_SELECTOR));
    if (nodes.length === 0) {
      return;
    }
    nodes.forEach(function (node) {
      // 容器里现在是 SVG，必须先换回源码，否则 mermaid 会去解析 SVG。
      restoreSource(node);
      node.removeAttribute(STATE_ATTR);
    });
    enqueueRender(nodes);
  }, 120);
}

/**
 * 把一次渲染排到链尾。
 *
 * mermaid 没有「全局渲染锁」：两次 run() 并发时，两边都在改同一批容器，
 * 结果就是串图。主题连点（dark → light 快速来回）会连着触发多次重画，
 * 这里把它们排成队列，一次只跑一轮。
 */
function enqueueRender(nodes) {
  renderChain = renderChain
    .then(function () {
      return renderNodes(nodes);
    })
    .catch(function (error) {
      console.error("[mermaid] 渲染失败：", error);
    });
  return renderChain;
}

function watchTheme() {
  new MutationObserver(function (records) {
    const changed = records.some(function (record) {
      return record.attributeName === "data-theme" || record.attributeName === "data-skin";
    });
    if (changed) {
      scheduleRerender();
    }
  }).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme", "data-skin"],
  });
}

function boot() {
  const nodes = Array.from(document.querySelectorAll(DIAGRAM_SELECTOR));
  // 没有图表的页面在这里就返回了：mermaid 那 3.5 MB 不会开始下载。
  if (nodes.length === 0) {
    return;
  }
  nodes.forEach(function (node) {
    // 只记第一次的源码；重复 boot（未来若有动态插入内容）不会覆盖成 SVG。
    if (!sources.has(node)) {
      sources.set(node, node.textContent || "");
    }
  });

  watchTheme();
  enqueueRender(nodes);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot, { once: true });
} else {
  boot();
}
