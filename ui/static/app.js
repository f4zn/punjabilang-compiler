/* PunjabiLang offline display UI — zero compiler logic in JavaScript. */
(function () {
  "use strict";

  const PHASE_INTROS = {
    1: "Source characters go in; the followpos DFA scans tokens and reports lexical errors.",
    2: "The PunjabiLang CFG goes in; FIRST/FOLLOW sets and the three-step LL(1) display version come out.",
    3: "The original grammar goes in; all five parsers are compared and the winner is chosen.",
    4: "Tokens go in; the winning LR table drives the parse to produce the trace, parse tree, and AST.",
    5: "The AST goes in; scopes, types, loops, and zero-division rules are checked and types are annotated.",
    6: "The annotated AST goes in; the interpreter executes it and captures printed output and final values.",
  };

  const TYPE_KEYWORDS = new Set(["ginti", "ashari", "lafz", "faisla"]);
  const BOOL_KEYWORDS = new Set(["sach", "jhoot"]);

  let staticData = null;
  let lastRun = null;
  let vizInstance = null;
  let keywordSet = new Set();
  let selectedLrParser = null;
  let lrVisitedOnly = true;
  let selectedLrStateLabel = null;
  let activePhase = 1;
  let openAllChoice = false;
  let lrShowAll = false;

  const elExample = document.getElementById("example-select");
  const elRunBtn = document.getElementById("run-btn");
  const elEditor = document.getElementById("code-editor");
  const elHighlight = document.getElementById("editor-highlight");
  const elLineNums = document.getElementById("line-numbers");
  const elOutput = document.getElementById("output-box");
  const elDiagList = document.getElementById("diagnostics-list");
  const elDiagSummary = document.getElementById("diag-summary");
  const elProgress = document.getElementById("progress-bar");
  const elPhases = document.getElementById("phases-container");
  const elTheme = document.getElementById("theme-btn");
  const elFileTab = document.getElementById("file-tab");
  const elStatusLeft = document.getElementById("status-left");
  const elStatusRight = document.getElementById("status-right");

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escDot(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/\\/g, "\\\\")
      .replace(/"/g, '\\"')
      .replace(/\r/g, "")
      .replace(/\n/g, "\\n");
  }

  function statusLabel(status) {
    if (status === "passed" || status === "pass") return "✓ Passed";
    if (status === "passed_with_warnings" || status === "warning") return "Warning";
    if (status === "failed" || status === "fail") return "× Failed";
    if (status === "not_needed") return "Not needed";
    return "Aje nahi (not reached)";
  }

  async function ensureViz() {
    if (vizInstance) return vizInstance;
    if (window.Viz && typeof window.Viz.instance === "function") {
      vizInstance = await window.Viz.instance();
    }
    return vizInstance;
  }

  /* ---------- Editor line numbers & visual keyword colours ---------- */
  function highlightSource(code) {
    const out = [];
    let i = 0;
    const n = code.length;
    while (i < n) {
      const ch = code[i];
      if (ch === "/" && code[i + 1] === "/") {
        let j = i;
        while (j < n && code[j] !== "\n") j++;
        out.push(`<span class="tok-comment">${esc(code.slice(i, j))}</span>`);
        i = j;
      } else if (ch === '"') {
        let j = i + 1;
        while (j < n && code[j] !== '"' && code[j] !== "\n") j++;
        if (j < n && code[j] === '"') j++;
        out.push(`<span class="tok-str">${esc(code.slice(i, j))}</span>`);
        i = j;
      } else if ((ch >= "A" && ch <= "Z") || (ch >= "a" && ch <= "z") || ch === "_") {
        let j = i + 1;
        while (
          j < n &&
          ((code[j] >= "A" && code[j] <= "Z") ||
            (code[j] >= "a" && code[j] <= "z") ||
            (code[j] >= "0" && code[j] <= "9") ||
            code[j] === "_")
        ) {
          j++;
        }
        const word = code.slice(i, j);
        if (TYPE_KEYWORDS.has(word)) {
          out.push(`<span class="tok-type">${esc(word)}</span>`);
        } else if (BOOL_KEYWORDS.has(word)) {
          out.push(`<span class="tok-bool">${esc(word)}</span>`);
        } else if (keywordSet.has(word)) {
          out.push(`<span class="tok-kw">${esc(word)}</span>`);
        } else {
          out.push(esc(word));
        }
        i = j;
      } else if (ch >= "0" && ch <= "9") {
        let j = i + 1;
        while (j < n && code[j] >= "0" && code[j] <= "9") j++;
        if (j < n && code[j] === ".") {
          let k = j + 1;
          while (k < n && code[k] >= "0" && code[k] <= "9") k++;
          if (k > j + 1) j = k;
        }
        out.push(`<span class="tok-num">${esc(code.slice(i, j))}</span>`);
        i = j;
      } else {
        out.push(esc(ch));
        i++;
      }
    }
    return out.join("") + (code.endsWith("\n") ? "\n" : "");
  }

  function syncEditor() {
    const text = elEditor.value;
    elHighlight.innerHTML = highlightSource(text);
    const lines = text.split("\n").length;
    const nums = [];
    for (let i = 1; i <= lines; i++) nums.push(i);
    elLineNums.textContent = nums.join("\n");
    elHighlight.scrollTop = elEditor.scrollTop;
    elHighlight.scrollLeft = elEditor.scrollLeft;
    elLineNums.scrollTop = elEditor.scrollTop;
  }

  function jumpToLine(lineNumber, columnNumber) {
    const lines = elEditor.value.split("\n");
    const targetLine = Math.max(1, Math.min(lines.length, lineNumber || 1));
    let offset = 0;
    for (let i = 0; i < targetLine - 1; i++) {
      offset += lines[i].length + 1;
    }
    const lineLen = lines[targetLine - 1].length;
    const colStart = Math.max(0, Math.min(lineLen, (columnNumber || 1) - 1));
    elEditor.focus();
    elEditor.setSelectionRange(offset + colStart, offset + lineLen);
    const lineHeight = 21;
    elEditor.scrollTop = Math.max(0, (targetLine - 3) * lineHeight);
    syncEditor();
  }

  /* ---------- Reusable Table Renderer ---------- */
  function renderTable(columns, rows, opts = {}) {
    if (!rows || rows.length === 0) {
      return `<div class="notice-box">${esc(opts.emptyText || "No rows to display.")}</div>`;
    }
    let wrapClass = opts.compact ? "table-wrap compact" : "table-wrap";
    if (opts.scrollInside) wrapClass += " scroll-box";
    if (opts.symbolTable) wrapClass = "symbol-table-wrap";
    const thead = columns.map((c) => `<th>${esc(c)}</th>`).join("");
    const tbody = rows
      .map((row) => {
        const cls = row._rowClass ? ` class="${esc(row._rowClass)}"` : "";
        const cells = columns
          .map((c) => {
            const val = row[c];
            const tdCls = opts.monoCols && opts.monoCols.has(c) ? ' class="mono"' : "";
            return `<td${tdCls}>${val && val.__html !== undefined ? val.__html : esc(val)}</td>`;
          })
          .join("");
        return `<tr${cls}>${cells}</tr>`;
      })
      .join("");
    return `<div class="${wrapClass}"><table class="data-table"><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table></div>`;
  }

  function renderSymbolTable(st, phase = null) {
    if (!st) {
      return `<div class="notice-box">Symbol table not reached.</div>`;
    }
    if (st.message) {
      return `<div class="notice-box">${esc(st.message)}</div>`;
    }
    let columns = st.columns;
    if (phase === 1) columns = ["Symbol", "Category", "First Seen"];
    if (phase === 4) columns = ["Symbol", "Category", "First Seen", "LR States"];
    if (phase === 5) columns = ["Symbol", "Category", "First Seen", "Scope", "Data Type"];
    if (phase === 6 || phase === "semantic") columns = ["Symbol", "Category", "First Seen", "Scope", "Data Type", "Value"];
    const rows = st.rows.map((row) => {
      const out = {};
      for (const col of columns) {
        if (col === "LR States") out[col] = row["DFA States"] || "";
        else out[col] = row[col];
      }
      return out;
    });
    return renderTable(columns, rows, {
      emptyText: "No identifiers in symbol table.",
      compact: true,
      symbolTable: true,
      monoCols: new Set(["Symbol", "Terminal", "DFA States", "Data Type", "Value"]),
    });
  }

  /* ---------- Interactive Viz.js Diagram Viewer ---------- */
  function createDiagramBox(title, dotString, options = {}) {
    const box = document.createElement("div");
    box.className = "diagram-box";

    const toolbar = document.createElement("div");
    toolbar.className = "diagram-toolbar";

    const btnIn = document.createElement("button");
    btnIn.type = "button";
    btnIn.textContent = "+";

    const btnOut = document.createElement("button");
    btnOut.type = "button";
    btnOut.textContent = "−";

    const btnFit = document.createElement("button");
    btnFit.type = "button";
    btnFit.textContent = "Fit";

    const searchInput = document.createElement("input");
    searchInput.type = "text";
    searchInput.placeholder = options.searchPlaceholder || "Search node…";
    searchInput.setAttribute("aria-label", `Search ${title}`);

    const searchCount = document.createElement("span");
    searchCount.className = "muted-note";

    const leftControls = document.createElement("div");
    leftControls.className = "diagram-toolbar-left";
    if (options.extraControls) {
      for (const el of options.extraControls) leftControls.appendChild(el);
    }
    const rightControls = document.createElement("div");
    rightControls.className = "diagram-toolbar-right";
    const zoomGroup = document.createElement("div");
    zoomGroup.className = "zoom-group";
    zoomGroup.append(btnOut, btnFit, btnIn);
    rightControls.append(searchInput, searchCount, zoomGroup);
    toolbar.append(leftControls, rightControls);

    const viewport = document.createElement("div");
    viewport.className = "diagram-viewport";
    if (options.height) viewport.style.height = `${options.height}px`;

    const canvas = document.createElement("div");
    canvas.className = "diagram-canvas";
    canvas.innerHTML = `<div style="padding:12px;color:#4b5563;">Rendering diagram…</div>`;
    viewport.appendChild(canvas);

    box.append(toolbar, viewport);
    if (options.inspectorEl) {
      box.appendChild(options.inspectorEl);
    }

    let scale = 1;
    let tx = 16;
    let ty = 16;
    let svgEl = null;

    function applyTransform() {
      canvas.style.transform = `translate(${tx}px, ${ty}px) scale(${scale})`;
    }

    function fitToView() {
      if (!svgEl) return;
      const vw = viewport.clientWidth || 700;
      const vh = viewport.clientHeight || 360;
      const w = svgEl.clientWidth;
      const h = svgEl.clientHeight;
      const pad = 24;
      const s = Math.min((vw - pad) / Math.max(w, 1), (vh - pad) / Math.max(h, 1), 1.2);
      scale = Math.max(0.05, Math.min(2.5, s));
      tx = (vw - w * scale) / 2 - canvas.offsetLeft;
      ty = (vh - h * scale) / 2;
      applyTransform();
    }

    function zoomBy(factor) {
      const vw = viewport.clientWidth || 700;
      const vh = viewport.clientHeight || 360;
      const cx = vw / 2;
      const cy = vh / 2;
      const newScale = Math.max(0.05, Math.min(4, scale * factor));
      const ratio = newScale / scale;
      tx = cx - (cx - tx) * ratio;
      ty = cy - (cy - ty) * ratio;
      scale = newScale;
      applyTransform();
    }

    function focusNode(node) {
      if (!node) return;
      if (scale < 0.95) {
        scale = 0.95;
        applyTransform();
      }
      const frame = viewport.getBoundingClientRect();
      const target = node.getBoundingClientRect();
      tx += frame.left + frame.width * 0.35 - target.left - target.width / 2;
      ty += frame.top + frame.height / 2 - target.top - target.height / 2;
      applyTransform();
    }
    box.focusNode = focusNode;
    btnIn.addEventListener("click", () => zoomBy(1.25));
    btnOut.addEventListener("click", () => zoomBy(0.8));
    btnFit.addEventListener("click", fitToView);

    // Pan with drag
    let dragging = false;
    let startX = 0;
    let startY = 0;
    viewport.addEventListener("pointerdown", (e) => {
      if (e.target.closest("g.node")) return;
      viewport.setPointerCapture(e.pointerId);
      dragging = true;
      startX = e.clientX - tx;
      startY = e.clientY - ty;
    });
    viewport.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      tx = e.clientX - startX;
      ty = e.clientY - startY;
      applyTransform();
    });
    viewport.addEventListener("lostpointercapture", () => {
      dragging = false;
    });
    viewport.addEventListener("click", (e) => {
      if (e.target.closest("g.node")) return;
      if (typeof options.onEmptyReset === "function") options.onEmptyReset();
    });

    // Ctrl+wheel zoom so normal page scroll stays smooth
    viewport.addEventListener(
      "wheel",
      (e) => {
        if (!e.ctrlKey && !e.metaKey) return;
        e.preventDefault();
        zoomBy(e.deltaY < 0 ? 1.15 : 0.87);
      },
      { passive: false }
    );

    searchInput.addEventListener("input", () => {
      if (!svgEl) return;
      const q = searchInput.value.trim().toLowerCase();
      const nodes = svgEl.querySelectorAll("g.node");
      let hits = 0;
      let firstHit = null;
      nodes.forEach((node) => {
        const titleText = (node.querySelector("title")?.textContent || "").toLowerCase();
        const labelText = (node.textContent || "").toLowerCase();
        const matched = q.length > 0 && (titleText.includes(q) || labelText.includes(q));
        node.classList.toggle("search-hit", matched);
        if (matched) {
          hits++;
          if (!firstHit) firstHit = node;
        }
      });
      searchCount.textContent = q ? `${hits} match${hits === 1 ? "" : "es"}` : "";
      if (firstHit) focusNode(firstHit);
      if (firstHit && options.onNodeClick) {
        const key = firstHit.querySelector("title")?.textContent || "";
        options.onNodeClick(key);
      }
    });

    ensureViz().then((viz) => {
      if (!viz) {
        canvas.innerHTML = `<div style="padding:12px;color:#c62828;">Viz.js failed to load offline.</div>`;
        return;
      }
      try {
        svgEl = viz.renderSVGElement(dotString);
        canvas.innerHTML = "";
        canvas.appendChild(svgEl);
        if (options.onNodeClick) {
          svgEl.querySelectorAll("g.node").forEach((node) => {
            node.addEventListener("click", (ev) => {
              ev.stopPropagation();
              const key = node.querySelector("title")?.textContent || "";
              options.onNodeClick(key);
            });
          });
        }
        requestAnimationFrame(() => {
          fitToView();
          if (options.initialState && scale < 0.65) {
            const start = [...svgEl.querySelectorAll("g.node")].find(node =>
              node.querySelector("title")?.textContent === options.initialState);
            focusNode(start);
          }
        });
      } catch (err) {
        canvas.innerHTML = `<div style="padding:12px;color:#c62828;">Diagram error: ${esc(err.message)}</div>`;
      }
    });

    return box;
  }

  /* ---------- DOT Builders ---------- */
  function dotTheme() {
    return { bg:"#ffffff", panel:"#ffffff", text:"#000000", muted:"#000000", line:"#000000", accent:"#000000", type:"#000000", value:"#000000", visited:"#FFF3B0", failed:"#ffffff", failedLine:"#000000", passed:"#ffffff" };
  }
  function dotLabelLines(lines) {
    return lines.map((line) => escDot(String(line))).join("\\n");
  }
  function buildLexerDfaDot(dfa, usedOnly = false, usage = null) {
    const c = dotTheme();
    const usedStates = new Set(usage ? usage.used_lexer_states || [] : []);
    const usedEdges = new Set((usage ? usage.used_lexer_edges || [] : []).map((e) => `${e.from}->${e.to}`));
    const showState = (sid) => !usedOnly || usedStates.has(sid);
    const labelMap = {
      LETTER: "letter", DIGIT: "digit", DOT: ".", QUOTE: '"', SLASH: "/",
      NEWLINE: "newline", WS: "space", EQ: "=", BANG: "!", LT: "<", GT: ">",
      AMP: "&", PIPE: "|", PLUS: "+", MINUS: "-", STAR: "*", PERCENT: "%",
      LPAREN: "(", RPAREN: ")", LBRACE: "{", RBRACE: "}", SEMI: ";",
    };
    const displayLabels = (labels) => {
      if (labels.includes("NEWLINE") && labels.includes("WS")) {
        const others = labels.filter((label) => label !== "NEWLINE" && label !== "WS");
        return ["newline, space", ...others.map((label) => labelMap[label] || label)].join(", ");
      }
      if (labels.length > 4) return "except quote or newline";
      if (labels.includes("NEWLINE")) {
        const others = labels.filter((label) => label !== "NEWLINE");
        return ["newline", ...others.map((label) => labelMap[label] || label)].join(", ");
      }
      if (labels.length === 1) return `"${labelMap[labels[0]] || labels[0]}"`;
      return labels.map((label) => `"${labelMap[label] || label}"`).join(", ");
    };
    const lines = [
      "digraph LexerDFA {",
      '  rankdir=LR;',
      `  graph [pad="0.17", nodesep="0.20", ranksep="0.25"];`,
      `  node [fontname="Courier", fontsize=14, fontcolor="#000000", shape=circle, color="#000000", penwidth=1.3];`,
      `  edge [fontname="Courier", fontsize=14, fontcolor="#000000", color="#000000", penwidth=1.3];`,
      '  __start [shape=point, width=0.12];',
      `  __start -> S${dfa.start_state};`,
    ];
    for (const st of dfa.states) {
      if (!showState(st.state)) continue;
      const label = dotLabelLines(
        st.is_accepting
          ? [`S${st.state}`, st.accepts || ""]
          : [`S${st.state}`]
      );
      let shape = st.is_accepting ? "doublecircle" : "circle";
      let fill = c.bg;
      let color = c.line;
      if (st.category === "error") {
        fill = c.failed;
        color = c.failedLine;
      } else if (st.category === "ignored") {
        fill = c.panel;
        color = c.muted;
      } else if (st.is_accepting) {
        fill = c.bg;
        color = c.line;
      }
      lines.push(
        `  S${st.state} [shape=${shape}, fixedsize=true, width=1.05, height=1.05, style=filled, fillcolor="#ffffff", color="#000000", penwidth=1.3, label="${label}"];`
      );
    }
    for (const edge of dfa.edges) {
      if (usedOnly && (!usedStates.has(edge.from) || !usedStates.has(edge.to) || !usedEdges.has(`${edge.from}->${edge.to}`))) continue;
      const lbl = displayLabels(edge.labels);
      lines.push(
        `  S${edge.from} -> S${edge.to} [label="${escDot(lbl)}", penwidth=${usedEdges.has(`${edge.from}->${edge.to}`) ? 3 : 1.3}];`
      );
    }
    lines.push("}");
    return lines.join("\n");
  }

  function buildLrDfaDot(automaton, visitedSet, errorState, visitedOnly, usedEdges = null) {
    const states = visitedOnly ? usedEdges?.states || visitedSet : null;
    const lines = [
      "digraph LRDFA {",
      'graph [rankdir=LR, pad=0.25, nodesep=0.46, ranksep=0.85, splines=spline, mclimit=6];',
      'node [shape=plain, fontname="Courier", fontsize=17];',
      'edge [fontname="Courier", fontsize=17, color="#111111", penwidth=1.5, arrowsize=0.8];',
      'start [shape=point, width=0.1]; start -> I0;',
    ];
    for (const state of automaton.states) {
      if (states && !states.has(state.label)) continue;
      const failed = state.label === errorState;
      const color = failed ? "#c62828" : "#111111";
      const accepting = state.label === automaton.accepting_state;
      const items = state.items.map(item =>
        '<TR><TD ALIGN="LEFT">' + esc(item.replace(" -> ", " → ")) + '</TD></TR>'
      ).join("");
      const label = `<TABLE BORDER="${accepting ? 3 : 1}" COLOR="${color}" BGCOLOR="${failed ? "#fdecea" : "#ffffff"}" CELLBORDER="0" CELLSPACING="0" CELLPADDING="6">
        <TR><TD BGCOLOR="#f1f1f1" BORDER="1" SIDES="B"><B>${state.label}${accepting ? " · Accept" : ""}</B></TD></TR>
        ${items}</TABLE>`;
      lines.push(`${state.label} [label=<${label}>];`);
    }
    const edges = visitedOnly && usedEdges ? usedEdges.edgeRows : automaton.edges;
    for (const edge of edges) {
      if (states && (!states.has(edge.from) || !states.has(edge.to))) continue;
      lines.push(`${edge.from} -> ${edge.to} [label=<<TABLE BORDER="0" CELLBORDER="0" CELLPADDING="3" BGCOLOR="white"><TR><TD>${esc(edge.symbol)}</TD></TR></TABLE>>];`);
    }
    lines.push("}");
    return lines.join("\n");
  }

  function buildParseTreeDot(root) {
    const c = dotTheme();
    let counter = 0;
    const lines = [
      "digraph ParseTree {",
      "  rankdir=TB;",
      `  graph [pad="0.17", nodesep="0.20", ranksep="0.25"];`,
      `  node [fontname="Courier", fontsize=14, fontcolor="#000000", shape=box, style="rounded,filled", fillcolor="#ffffff", color="#000000", penwidth=1.3];`,
      `  edge [color="#000000", fontcolor="#000000", penwidth=1.3, arrowhead=none];`,
    ];
    function walk(node) {
      const id = `pt${counter++}`;
      if (node.is_terminal) {
        const lblLines = node.lexeme && node.lexeme !== node.symbol
          ? [node.symbol, node.lexeme]
          : [node.symbol];
        lines.push(
          `  ${id} [fillcolor="#ffffff", color="#000000", fontcolor="#000000", label="${dotLabelLines(lblLines)}"];`
        );
      } else {
        const lblLines = node.children.length === 0 ? [node.symbol, "ε"] : [node.symbol];
        lines.push(`  ${id} [fillcolor="#ffffff", color="#000000", fontcolor="#000000", label="${dotLabelLines(lblLines)}"];`);
        for (const ch of node.children) {
          const cid = walk(ch);
          lines.push(`  ${id} -> ${cid};`);
        }
      }
      return id;
    }
    walk(root);
    lines.push("}");
    return lines.join("\n");
  }

  function buildAstDot(root, annotated) {
    const c = dotTheme();
    let counter = 0;
    const lines = [
      "digraph AST {",
      "  rankdir=TB;",
      `  graph [pad="0.17", nodesep="0.20", ranksep="0.25"];`,
      `  node [fontname="Courier", fontsize=14, fontcolor="#000000", shape=box, style="rounded,filled", fillcolor="#ffffff", color="#000000", penwidth=1.3];`,
      `  edge [color="#000000", fontcolor="#000000", penwidth=1.3, arrowhead=vee];`,
    ];
    function walk(node) {
      const id = `a${counter++}`;
      const k = node.kind;
      let lblLines = [k];
      let fill = c.bg;
      let color = c.line;

      if (k === "Decl") lblLines = [`Decl: ${node.declared_type} ${node.name}`];
      else if (k === "Assign") lblLines = [`Assign: ${node.name}`];
      else if (k === "BinaryOp") lblLines = [node.operator];
      else if (k === "UnaryOp") lblLines = [`Unary: ${node.operator}`];
      else if (k === "Identifier") lblLines = [node.name];
      else if (k === "Literal") lblLines = [String(node.raw_lexeme || node.value)];
      else if (k === "Break") lblLines = ["ruk (break)"];
      else if (k === "Print") lblLines = ["Print"];

      if (annotated && node.data_type) {
        if (k === "Literal" || k === "BinaryOp" || k === "UnaryOp") {
          const main = k === "Literal"
            ? String(node.raw_lexeme || node.value)
            : k === "BinaryOp"
              ? node.operator
              : `Unary: ${node.operator}`;
          lblLines = [`${main} [${node.data_type}]`];
        } else {
          lblLines.push(`[${node.data_type}]`);
        }
        if (node.data_type === "error") {
          fill = "#ffffff";
          color = "#000000";
        } else if (node.scope) {
          lblLines.push(node.scope);
          fill = "#ffffff";
          color = "#000000";
        } else if (node.data_type !== "void") {
          fill = "#ffffff";
        }
      }
      lines.push(`  ${id} [fillcolor="${fill}", color="${color}", fontcolor="#000000", label="${dotLabelLines(lblLines)}"];`);

      const children = [];
      if (node.statements) children.push(...node.statements);
      if (node.condition) children.push(node.condition);
      if (node.initializer) children.push(node.initializer);
      if (node.value && k === "Assign") children.push(node.value);
      if (node.expression) children.push(node.expression);
      if (node.left) children.push(node.left);
      if (node.right) children.push(node.right);
      if (node.operand) children.push(node.operand);
      if (node.then_block) children.push(node.then_block);
      if (node.else_branch) children.push(node.else_branch);
      if (node.body) children.push(node.body);

      for (const ch of children) {
        const cid = walk(ch);
        lines.push(`  ${id} -> ${cid};`);
      }
      return id;
    }
    walk(root);
    lines.push("}");
    return lines.join("\n");
  }

  /* ---------- Left Pane Diagnostics & Output ---------- */
  function renderLeftOutputAndDiagnostics(run) {
    const errs = run.errors || [];
    const warns = run.warnings || [];
    if (errs.length) {
      elStatusLeft.textContent = `✕ Ghalti: line ${errs[0].line}`;
    } else {
      elStatusLeft.textContent = `✓ Vadhiya! ${errs.length} errors, ${warns.length} warnings`;
    }
    const tokenCount = run.phases && run.phases[0] ? run.phases[0].tokens.length : 0;
    const parserName = run.phases && run.phases[2] ? run.phases[2].winner : "";
    const outputText = run.output && run.output.length ? run.output.join(", ") : "(none)";
    elStatusRight.textContent = `${tokenCount} tokens | ${parserName} | ${outputText}`;
    if (run.output && run.output.length > 0) {
      elOutput.textContent = run.output.join("\n");
    } else if (run.failed_phase !== null) {
      elOutput.textContent = "(Stopped due to error — no output)";
    } else {
      elOutput.textContent = "(Program produced no output)";
    }

    const parts = [];
    if (errs.length) parts.push(`${errs.length} error${errs.length === 1 ? "" : "s"}`);
    if (warns.length) parts.push(`${warns.length} warning${warns.length === 1 ? "" : "s"}`);
    elDiagSummary.textContent = parts.join(", ");

    elDiagList.innerHTML = "";
    if (errs.length === 0 && warns.length === 0) {
      elDiagList.innerHTML = `<div class="muted-note">No errors or warnings.</div>`;
      return;
    }
    const items = [
      ...errs.map((d) => ({ d, isWarn: false })),
      ...warns.map((d) => ({ d, isWarn: true })),
    ];
    for (const { d, isWarn } of items) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = isWarn ? "diag-item is-warning" : "diag-item";
      let html = `<div><strong>[${esc(d.phase)} ${isWarn ? "Warning" : "Error"}] Line ${esc(d.line)}, Col ${esc(d.column)}:</strong> ${esc(d.message)}</div>`;
      if (d.source_line) {
        html += `<pre class="diag-code">${esc(d.source_line)}\n${esc(d.pointer)}</pre>`;
      }
      if (d.hint) {
        html += `<div class="diag-hint">Hint: ${esc(d.hint.message)}</div>`;
        html += `<pre class="diag-code">${esc(d.hint.source_line)}\n${esc(d.hint.pointer)}</pre>`;
      }
      btn.innerHTML = html;
      btn.addEventListener("click", () => {
        const line = d.hint ? d.hint.line : d.line;
        const col = d.hint ? d.hint.column : d.column;
        jumpToLine(line, col);
      });
      elDiagList.appendChild(btn);
    }
  }

  /* ---------- Phase tabs and detail layout ---------- */
  function renderProgressBar(progress) {
    elProgress.innerHTML = "";
    for (const p of progress) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `step-pill status-${esc(p.status)}`;
      const reached =
        p.status !== "not_reached" &&
        (!lastRun || !lastRun.failedTab || p.phase <= lastRun.failedTab);
      const effectiveStatus = reached ? p.status : "not_reached";
      if (!reached) btn.disabled = true;
      btn.className = `step-pill status-${esc(effectiveStatus)}`;
      const tabMark = !reached ? "!" : (p.status === "failed" ? "✕" : "");
      const tabName = p.name;
      btn.innerHTML =
        `<span class="step-name">${esc(tabName)}${tabMark ? ` <span class="step-status">${tabMark}</span>` : ""}</span>`;
      if (p.phase === activePhase) btn.classList.add("active-tab");
      btn.addEventListener("click", () => setActivePhase(p.phase));
      elProgress.appendChild(btn);
    }
  }

  function getReachedCount() {
    if (!lastRun) return 0;
    return lastRun.failedTab || 7;
  }

  function makePhaseCard(phaseObj, result, sentence) {
    const card = document.createElement("section");
    card.id = `phase-${phaseObj.phase}`;
    card.className = "phase-card";
    card.innerHTML =
      `<div class="phase-heading-row"><div class="phase-heading-copy">` +
      `<div class="phase-result" role="heading" aria-level="2">${esc(result)}</div>` +
      `<p class="phase-intro">${esc(sentence)}</p></div>` +
      `<button id="open-all-details" class="open-all-button" type="button">Open all</button></div>`;
    const openAll = card.querySelector("#open-all-details");
    openAll.addEventListener("click", () => {
      openAllChoice = !openAllChoice;
      syncOpenAllChoice();
    });
    return card;
  }

  function addDetail(card, title, open, buildContent) {
    const details = document.createElement("details");
    details.className = "phase-details";
    details.open = false;
    const summary = document.createElement("summary");
    summary.textContent = title;
    details.appendChild(summary);
    const content = document.createElement("div");
    content.className = "details-content";
    details.appendChild(content);
    let built = false;
    const build = () => {
      if (built) return;
      built = true;
      buildContent(content);
    };
    details.addEventListener("toggle", () => {
      if (details.open) build();
    });
    details._buildDetail = build;
    card.appendChild(details);
    return details;
  }

  function syncOpenAllChoice() {
    document.querySelectorAll("#phases-container .phase-card").forEach((card) => {
      card.hidden = Number(card.id.slice(-1)) !== activePhase;
    });
    const activeCard = document.getElementById(`phase-${activePhase}`);
    if (!activeCard) return;
    const sections = [...activeCard.querySelectorAll(".phase-details")];
    sections.forEach((details, index) => {
      details.open = openAllChoice;
      if (details.open && typeof details._buildDetail === "function") {
        details._buildDetail();
      }
    });
    const openAllBtn = activeCard.querySelector(".open-all-button");
    if (openAllBtn) {
      openAllBtn.textContent = openAllChoice ? "Close all" : "Open all";
      openAllBtn.setAttribute("aria-pressed", openAllChoice ? "true" : "false");
    }
  }

  function setActivePhase(phase) {
    activePhase = phase;
    syncOpenAllChoice();
    renderProgressBar(lastRun ? lastRun.tabs : []);
    renderPhaseNavigation();
    elPhases.scrollTo({ top: 0, behavior: "smooth" });
    const activeTab = elProgress.querySelector(".active-tab");
    if (activeTab) activeTab.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  function renderPhaseNavigation() {
    const existing = document.getElementById("phase-navigation");
    if (existing) existing.remove();
    const activeCard = document.getElementById(`phase-${activePhase}`);
    if (!activeCard) return;
    const nav = document.createElement("div");
    nav.id = "phase-navigation";
    nav.className = "phase-navigation";
    const prev = document.createElement("button");
    prev.type = "button";
    prev.className = "bottom-prev";
    prev.textContent = "← Pichhe";
    prev.disabled = activePhase <= 1;
    prev.hidden = activePhase <= 1;
    prev.addEventListener("click", () => setActivePhase(activePhase - 1));
    const next = document.createElement("button");
    next.type = "button";
    next.className = "bottom-next";
    next.textContent = "Agge →";
    const reachedCount = getReachedCount();
    next.disabled = activePhase >= reachedCount;
    next.addEventListener("click", () => setActivePhase(activePhase + 1));
    next.hidden = activePhase >= reachedCount;
    nav.append(prev, next);
    activeCard.appendChild(nav);
  }

  function diagnosticsPanel(errors = [], warnings = []) {
    if (!errors.length && !warnings.length) return "";
    const source = item => `<pre>${esc(item.source_line)}\n${esc(item.pointer)}</pre>`;
    const rows = [...errors, ...warnings].map((item, i) => {
      const hint = item.hint;
      return `<details><summary>
        <span class="${i < errors.length ? "problem" : ""}">${i < errors.length ? "×" : "!"} L${esc(item.line)} · Col ${esc(item.column)}</span>
        <span>${esc(item.message)}${hint ? " · " + esc(hint.message) : ""}</span>
        </summary>${source(item)}${hint ? source(hint) : ""}</details>`;
    });
    const first = errors[0] || warnings[0];
    return `<section class="diagnostics" aria-label="Diagnostics">
      <header>Problems (${rows.length})<button data-fix-line="${Number(first.line)}" data-col="${Number(first.column)}">Code Badlo →</button></header>
      ${rows.join("")}</section>`;
  }

  document.addEventListener("click", event => {
    const fix = event.target.closest("[data-fix-line]");
    if (!fix) return;
    showScreen("editor");
    jumpToLine(Number(fix.dataset.fixLine), Number(fix.dataset.col));
  });

  /* ---------- Phase 1: Lexical ---------- */
  function tokenClass(tokenType) {
    if (keywordSet.has(tokenType)) return "Keyword";
    if (tokenType === "id") return "Identifier";
    if (["int", "float", "string", "sach", "jhoot", "badnum"].includes(tokenType)) return "Literal";
    if (["=", "+", "-", "*", "/", "%", "==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"].includes(tokenType)) return "Operator";
    if (["(", ")", "{", "}", ";"].includes(tokenType)) return "Delimiter";
    return "Literal";
  }

  function tokenTypeLabel(tokenType) {
    if (["shuru","mukao","rakh","badal","dass","vekh","warna","dohra","ruk","ginti","ashari","lafz","faisla","sach","jhoot"].includes(tokenType)) return "Keyword";
    if (tokenType === "id") return "Identifier";
    if (tokenType === "int") return "Integer";
    if (tokenType === "float") return "Float";
    if (tokenType === "string") return "String";
    if (["=", "+", "-", "*", "/", "%", "==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"].includes(tokenType)) return "Operator";
    if (["(", ")", "{", "}", ";"].includes(tokenType)) return "Delimiter";
    return "Literal";
  }

  function renderPhase1(p) {
    const rt = p.regex_tree;
    const dfa = p.lexer_dfa;
    const firstError = p.errors && p.errors[0];
    const result = firstError
      ? `Ghalti (error): line ${firstError.line}`
      : `${p.tokens.length} tokens found`;
    const card = makePhaseCard(
      p,
      firstError ? `Ghalti (error): line ${firstError.line}` : result,
      firstError ? firstError.message : "Your code is split into words, called tokens."
    );

    const tokRows = p.tokens.map((t) => ({
      Lexeme: t.lexeme,
      "Token Type": tokenTypeLabel(t.token_type),
      "Line:Col": `L${t.line}:C${t.column}`,
    }));
    addDetail(card, "Tokens", true, (content) => {
      content.innerHTML = renderTable(
        ["Lexeme", "Token Type", "Line:Col"],
        tokRows,
        { emptyText: "No tokens scanned.", compact: true, monoCols: new Set(["Lexeme", "Token Type", "Line:Col"]) }
      );
    });
    addDetail(card, "Symbol table", false, (content) => {
      content.innerHTML = renderSymbolTable(p.symbol_table, 1);
    });
    if (new URLSearchParams(location.search).get("extra") === "1") {
    addDetail(card, "Lexer DFA", false, (content) => {
      content.innerHTML = "";
      let lexerUsedOnly = true;
      const switchEl = document.createElement("select");
      switchEl.setAttribute("aria-label", "Lexer DFA view");
      switchEl.innerHTML =
        `<option value="used">Used by your code</option>` +
        `<option value="all">All ${dfa.state_count} states</option>`;
      const host = document.createElement("div");
      const renderLexer = () => {
        host.innerHTML = "";
        host.appendChild(createDiagramBox("Lexer DFA", buildLexerDfaDot(dfa, lexerUsedOnly, p), {
          searchPlaceholder: "Search state or token…",
          extraControls: [switchEl],
          height: 520,
        }));
      };
      switchEl.addEventListener("change", () => {
        lexerUsedOnly = switchEl.value === "used";
        renderLexer();
      });
      content.appendChild(host);
      renderLexer();
    });
    addDetail(card, "How the DFA was built", false, (content) => {
      const reRows = rt.token_res.map((r) => ({
        Priority: r.priority,
        Rule: r.token_kind,
        Category: r.category,
        "Regular Expression": r.display_regex,
      }));
      const fpRows = rt.followpos_table.map((r) => ({
        Position: r.position,
        Symbol: r.symbol,
        Rule: r.rule,
        Followpos: `{${r.followpos.join(", ")}}`,
      }));
      const tCols = ["State", "Accepting", ...dfa.char_classes];
      const tRows = dfa.states.map((st) => {
        const row = { State: `S${st.state}`, Accepting: st.is_accepting ? `${st.accepts} (${st.category})` : "—" };
        for (const cls of dfa.char_classes) row[cls] = st.transitions[cls] !== undefined ? `S${st.transitions[cls]}` : "";
        return row;
      });
      content.innerHTML =
        `<h3>Token Regular Expressions</h3>${renderTable(["Priority", "Rule", "Category", "Regular Expression"], reRows, { compact: true })}` +
        `<h3>Keyword Lookup Table</h3><div class="keyword-chips">${p.keywords.map((k) => `<span class="kw-chip">${esc(k)}</span>`).join("")}</div>` +
        `<h3>Followpos Table (${fpRows.length} positions)</h3>${renderTable(["Position", "Symbol", "Rule", "Followpos"], fpRows, { compact: true, scrollInside: true })}` +
        `<h3>DFA Transition Table</h3>${renderTable(tCols, tRows, { compact: true, scrollInside: true, monoCols: new Set(["State", ...dfa.char_classes]) })}`;
    });
    }

    return card;
  }

  /* ---------- Phase 2: Grammar ---------- */
  function renderGrammarGroupedText(g) {
    return g.grouped.map((row) => row.display).join("\n");
  }

  function renderPhase2(p) {
    const g = p.grammar;
    const ll1d = p.ll1_display;
    const card = makePhaseCard(p, `${g.production_count} grammar rules`, "The rules that decide which programs are valid.");
    addDetail(card, "Language definition", false, (content) => {
      const keywordRows = [
        { Keyword: "shuru", Meaning: "begin", "Used for": "Start of a program" },
        { Keyword: "mukao", Meaning: "finish it", "Used for": "End of a program" },
        { Keyword: "rakh", Meaning: "keep", "Used for": "Declare a new variable" },
        { Keyword: "badal", Meaning: "change", "Used for": "Give a variable a new value" },
        { Keyword: "dass", Meaning: "tell", "Used for": "Print a value" },
        { Keyword: "vekh", Meaning: "look", "Used for": "If" },
        { Keyword: "warna", Meaning: "otherwise", "Used for": "Else; warna vekh is else-if" },
        { Keyword: "dohra", Meaning: "repeat", "Used for": "While loop" },
        { Keyword: "ruk", Meaning: "stop", "Used for": "Break out of a loop" },
        { Keyword: "ginti", Meaning: "counting", "Used for": "Integer type" },
        { Keyword: "ashari", Meaning: "decimal", "Used for": "Float type" },
        { Keyword: "lafz", Meaning: "word", "Used for": "String type" },
        { Keyword: "faisla", Meaning: "decision", "Used for": "Boolean type" },
        { Keyword: "sach", Meaning: "true", "Used for": "Boolean value" },
        { Keyword: "jhoot", Meaning: "false", "Used for": "Boolean value" },
      ];
      content.innerHTML =
        `<h3>Keywords</h3>${renderTable(["Keyword", "Meaning", "Used for"], keywordRows, { compact: true })}` +
        `<h3>Token rules</h3>${renderTable(
          ["Type", "Rule", "Valid", "Not valid"],
          [
            { Type:"Identifier", Rule:"A letter or _, then letters, digits or _; not a keyword", Valid:"kul, dost_2", "Not valid":"2dost, rakh" },
            { Type:"Integer", Rule:"One or more digits", Valid:"4", "Not valid":"4a" },
            { Type:"Float", Rule:"Digits, a dot, digits", Valid:"150.0", "Not valid":"150." },
            { Type:"String", Rule:"Text between double quotes, on one line", Valid:'"wadda"', "Not valid":'"wadda' },
            { Type:"Comment", Rule:"From // to the end of the line; ignored", Valid:"// chai", "Not valid":"-" },
          ],
          { compact:true }
        )}` +
        `<h3>Operators and delimiters</h3>${renderTable(
          ["Symbol", "Used for"],
          [
            { Symbol:"=", "Used for":"Assign a value" },
            { Symbol:"+ - * / %", "Used for":"Arithmetic; + also joins strings; / always gives ashari" },
            { Symbol:"== !=", "Used for":"Equal, not equal" },
            { Symbol:"< > <= >=", "Used for":"Compare numbers" },
            { Symbol:"&& || !", "Used for":"And, or, not" },
            { Symbol:"( )", "Used for":"Group an expression or hold a condition" },
            { Symbol:"{ }", "Used for":"Start and end of a block" },
            { Symbol:";", "Used for":"End of a statement" },
          ],
          { compact:true }
        )}`;
    });
    addDetail(card, "Grammar rules", true, (content) => {
      content.innerHTML = `<pre class="grammar-pre">${esc(renderGrammarGroupedText(g))}</pre>`;
    });
    const ft = ll1d.final_ll1_table;
    addDetail(card, "FIRST and FOLLOW", false, (content) => {
      const ffRows = p.first_follow.table.map((r) => ({
        "Non-Terminal": r.non_terminal,
        "FIRST": `{ ${r.first.join(", ")} }`,
        "FOLLOW": `{ ${r.follow.join(", ")} }`,
      }));
      content.innerHTML = renderTable(["Non-Terminal", "FIRST", "FOLLOW"], ffRows, { compact: true });
    });
    if (new URLSearchParams(location.search).get("extra") === "1") addDetail(card, "LL(1) version", false, (content) => {
      const ll1Cols = ["Non-Terminal", ...ft.terminals];
      const ll1Rows = ft.non_terminals.map((nt) => {
        const row = { "Non-Terminal": nt };
        for (const t of ft.terminals) row[t] = (ft.table[nt] && ft.table[nt][t] || []).join(" | ");
        return row;
      });
      content.innerHTML =
        `<p class="muted-note">${esc(ll1d.display_only_note)} Final left-factored table: ${ft.is_conflict_free ? "Conflict-free" : `${ft.conflict_count} conflict(s)`}.</p>` +
        `<h3>Step 1: Original Grammar</h3><pre class="grammar-pre">${esc(renderGrammarGroupedText(ll1d.step_1_original))}</pre>` +
        `<h3>Step 2: Left Recursion Removed</h3><pre class="grammar-pre">${esc(renderGrammarGroupedText(ll1d.step_2_left_recursion_removed))}</pre>` +
        `<h3>Step 3: Left Factored</h3><pre class="grammar-pre">${esc(renderGrammarGroupedText(ll1d.step_3_left_factored))}</pre>` +
        `<h3>Final LL(1) Parsing Table</h3>${renderTable(ll1Cols, ll1Rows, { compact: true, monoCols: new Set(ll1Cols) })}`;
    });
    return card;
  }

  /* ---------- Phase 3: Parser ---------- */
  function renderLrSection(container, p, p4) {
    container.innerHTML = "";
    if (p.guided) selectedLrParser = p.winner;
    const parserNames = p.guided ? [p.winner] : ["SLR(1)", "LALR(1)", "CLR(1)", "LR(0)"];
    if (!selectedLrParser || !p.parsers[selectedLrParser]) {
      selectedLrParser = p.winner;
    }
    const activeParser = p.parsers[selectedLrParser];
    const auto = activeParser.automaton;
    const visitedArr =
      p4 && p4.status !== "not_reached" && selectedLrParser === p.winner
        ? p4.visited_states || []
        : [];
    const visitedSet = new Set(visitedArr);
    const errorState =
      p4 && selectedLrParser === p.winner ? p4.error_state : null;
    const parseStates = [];
    const traceEdges = [];
    const traceEdgeKeys = new Set();
    const traceStates = new Set(["I0"]);
    for (const step of (p4 && p4.steps ? p4.steps : [])) {
      const parts = step.stack.trim().split(/\s+/);
      const states = parts.filter((part) => /^I\d+$/.test(part));
      const current = states.length ? states[states.length - 1] : "I0";
      parseStates.push(current);
      traceStates.add(current);
      for (let i = 0; i < parts.length - 2; i++) {
        const from = parts[i];
        const symbol = parts[i + 1];
        const to = parts[i + 2];
        if (!/^I\d+$/.test(from) || !/^I\d+$/.test(to)) continue;
        traceStates.add(from);
        traceStates.add(to);
        const key = `${from}|${symbol}|${to}`;
        if (!traceEdgeKeys.has(key)) {
          traceEdgeKeys.add(key);
          traceEdges.push({ from, symbol, to });
        }
      }
    }

    const selectEl = document.createElement("select");
    selectEl.hidden = Boolean(p.guided);
    selectEl.setAttribute("aria-label", "Select LR parser automaton");
    for (const name of parserNames) {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = `${name} (${p.parsers[name].states} states)${name === p.winner ? " — Winner" : ""}`;
      if (name === selectedLrParser) opt.selected = true;
      selectEl.appendChild(opt);
    }
    selectEl.addEventListener("change", () => {
      selectedLrParser = selectEl.value;
      selectedLrStateLabel = null;
      renderLrSection(container, p, p4);
    });

    const heading = document.createElement("h3");
    let lrUsedOnly = !lrShowAll && Boolean(visitedSet.size);
    const usedStateCount = lrUsedOnly && traceStates.size ? traceStates.size : auto.state_count;
    heading.textContent = p.guided ? `${selectedLrParser} · ${traceStates.size} states used by your code`
      : `${selectedLrParser} parser. Showing ${usedStateCount} of ${auto.state_count} states`;
    container.appendChild(heading);

    const visibleEdges = p.guided ? traceEdges : auto.edges;
    if (usedStateCount > 150) {
      const topBar = document.createElement("div");
      topBar.className = "search-bar-row";
      if (!p.guided) topBar.appendChild(selectEl);
      const searchIn = document.createElement("input");
      searchIn.type = "text";
      searchIn.placeholder = "Search state, item, or symbol…";
      topBar.appendChild(searchIn);
      const note = document.createElement("span");
      note.className = "muted-note";
      note.textContent = `${usedStateCount} states · Search by item or transition`;
      topBar.appendChild(note);
      container.appendChild(topBar);

      const tableHost = document.createElement("div");
      container.appendChild(tableHost);

      function renderSearchableStates() {
        const q = searchIn.value.trim().toLowerCase();
        const filtered = auto.states
          .filter((st) => {
            if (lrUsedOnly && !traceStates.has(st.label)) return false;
            if (!q) return true;
            if (st.label.toLowerCase().includes(q)) return true;
            return st.items.some((it) => it.toLowerCase().includes(q));
          })
          .map((st) => ({
            State: st.label,
            Items: st.items.join(" | "),
            Transitions: visibleEdges.filter(edge => edge.from === st.label)
              .map(edge => `${edge.symbol} → ${edge.to}`)
              .join(", "),
          }));
        tableHost.innerHTML = renderTable(
          ["State", "Items", "Transitions"],
          filtered,
          { compact: true, monoCols: new Set(["State", "Items", "Transitions"]) }
        );
      }
      searchIn.addEventListener("input", renderSearchableStates);
      renderSearchableStates();
      return;
    }

    const canFilterVisited = visitedSet.size > 0;
    const lrSwitch = document.createElement("select");
    lrSwitch.setAttribute("aria-label", "LR DFA view");
    lrSwitch.innerHTML =
      `<option value="used">Used by your code</option>` +
      `<option value="all">All ${auto.state_count} states</option>`;
    lrSwitch.value = lrUsedOnly ? "used" : "all";
    lrSwitch.disabled = !canFilterVisited;
    lrSwitch.addEventListener("change", () => {
      lrShowAll = lrSwitch.value === "all";
      lrUsedOnly = !lrShowAll;
      renderLrSection(container, p, p4);
    });

    const stepIndex = { value: 0 };
    const stepControls = document.createElement("span");
    stepControls.className = "lr-step-controls";
    const stepStatus = document.createElement("span");
    stepStatus.className = "lr-step-status";
    const prevStep = document.createElement("button");
    prevStep.type = "button";
    prevStep.textContent = "Previous step";
    const nextStep = document.createElement("button");
    nextStep.type = "button";
    nextStep.textContent = "Next step";
    stepControls.append(stepStatus, prevStep, nextStep);

    const inspector = document.createElement("div");
    inspector.className = "state-inspector";
    const stateMap = new Map(auto.states.map((s) => [s.label, s]));

    function showInspector(label) {
      const st = stateMap.get(label);
      if (!st) return;
      selectedLrStateLabel = label;
      const transText = visibleEdges.filter(edge => edge.from === label)
        .map(edge => `${edge.symbol} → ${edge.to}`)
        .join(", ");
      const flags = [];
      if (visitedSet.has(label)) flags.push("visited");
      if (errorState === label) flags.push("error state");
      inspector.textContent =
        `${label}${flags.length ? ` (${flags.join(", ")})` : ""}\n` +
        st.items.map((it) => `  ${it}`).join("\n") +
        (transText ? `\nTransitions: ${transText}` : "");
      const neighbourLabels = new Set([label]);
      for (const st2 of auto.states) {
        if (st2.label === label) {
          Object.values(st2.transitions).forEach((dst) => neighbourLabels.add(dst));
        }
        for (const [sym, dst] of Object.entries(st2.transitions)) {
          if (dst === label) neighbourLabels.add(st2.label);
        }
      }
      container.querySelectorAll("g.node").forEach((node) => {
        const key = node.querySelector("title")?.textContent || "";
        node.style.opacity = neighbourLabels.has(key) ? "1" : "0.72";
      });
    }

    if (selectedLrStateLabel && stateMap.has(selectedLrStateLabel)) {
      showInspector(selectedLrStateLabel);
    } else {
      inspector.textContent = "Click any state node above to inspect its LR items.";
    }
    const usedEdges = {
      states: traceStates,
      edges: new Set(traceEdges.map((edge) => `${edge.from}->${edge.to}|${edge.symbol}`)),
      edgeRows: traceEdges,
    };
    const initialStepState = parseStates.length ? parseStates[0] : "I0";
    const dot = buildLrDfaDot(auto, visitedSet, errorState, lrUsedOnly && canFilterVisited, usedEdges);
    const expand = document.createElement("button");
    expand.textContent = "Full screen";
    expand.onclick = () => {
      const expanded = box.classList.toggle("expanded");
      expand.textContent = expanded ? "Exit full screen" : "Full screen";
      expand.focus();
    };
    const box = createDiagramBox(`${selectedLrParser} LR DFA`, dot, {
      searchPlaceholder: "Search state (e.g. I47)…",
      extraControls: p.guided ? [expand] : [selectEl, lrSwitch, stepControls],
      initialState: initialStepState,
      inspectorEl: p.guided ? null : inspector,
      onNodeClick: showInspector,
      onEmptyReset: () => {
        selectedLrStateLabel = null;
        inspector.textContent = "Click any state node above to inspect its LR items.";
        container.querySelectorAll("g.node").forEach((node) => { node.style.opacity = "1"; });
      },
      height: 520,
    });
    box.classList.add("item-dfa");
    box.addEventListener("keydown", event => {
      if (event.key === "Escape" && box.classList.contains("expanded")) expand.click();
    });
    container.appendChild(box);
    if (p.guided) return;
    const showParseStep = (index) => {
      if (!p4 || !p4.steps || !p4.steps.length) return;
      stepIndex.value = Math.max(0, Math.min(p4.steps.length - 1, index));
      const step = p4.steps[stepIndex.value];
      const state = parseStates[stepIndex.value] || "I0";
      stepStatus.textContent = `Step ${stepIndex.value + 1} of ${p4.steps.length} - ${step.action}`;
      prevStep.disabled = stepIndex.value === 0;
      nextStep.disabled = stepIndex.value >= p4.steps.length - 1;
      inspector.textContent =
        `State ${state}\nStack: ${step.stack}\nAction: ${step.action}`;
      container.querySelectorAll("g.node").forEach((node) => {
        const key = node.querySelector("title")?.textContent || "";
        node.classList.toggle("selected-node", key === state);
        node.style.opacity = key === state ? "1" : "1";
      });
      showInspector(state);
      const node = [...container.querySelectorAll("g.node")].find((item) =>
        item.querySelector("title")?.textContent === state
      );
      box.focusNode(node);
    };
    prevStep.addEventListener("click", () => showParseStep(stepIndex.value - 1));
    nextStep.addEventListener("click", () => showParseStep(stepIndex.value + 1));
    showParseStep(0);
  }

  function renderPhase3(p, p4) {
    const card = makePhaseCard(
      p,
      `${p.winner} selected`,
      "It has no conflicts, and no other parser needs fewer states."
    );
    const compRows = p.comparison.map((row) => ({
      _rowClass: row.parser === p.winner ? "winner-row" : "",
      Parser: row.parser === p.winner ? `${row.parser} ★` : row.parser,
      States: row.states,
      "Table Size": row.table_size,
      "Build Time (ms)": row.build_time_ms,
      "Parse Steps": row.parse_steps,
      Conflicts: row.conflicts,
      Status: {
        __html: `<span class="status-badge status-${row.conflict_free ? "pass" : "fail"}">${row.conflict_free ? "Conflict-free" : "Conflicts"}</span>`,
      },
      Reason: row.reason,
    }));
    addDetail(card, "Parser comparison", true, (content) => {
      content.innerHTML = renderTable(
        ["Parser", "States", "Table Size", "Build Time (ms)", "Parse Steps", "Conflicts", "Status", "Reason"],
        compRows,
        { monoCols: new Set(["States", "Table Size", "Build Time (ms)", "Parse Steps", "Conflicts"]) }
      ) + `<p class="selection-full-reason"><strong>Selection reason:</strong> ${esc(p.selection_reason)}</p>`;
    });
    addDetail(card, `${p.winner} DFA`, false, (content) => {
      renderLrSection(content, p, p4);
    });
    const winTbl = p.parsers[p.winner];
    const agCols = ["State", ...winTbl.terminals, ...winTbl.non_terminals];
    const agRows = [];
    for (let i = 0; i < winTbl.states; i++) {
      const lbl = `I${i}`;
      const row = { State: lbl };
      const actRow = winTbl.action[lbl] || {};
      const gotoRow = winTbl.goto[lbl] || {};
      for (const t of winTbl.terminals) row[t] = actRow[t] || "";
      for (const nt of winTbl.non_terminals) row[nt] = gotoRow[nt] || "";
      agRows.push(row);
    }
    addDetail(card, "ACTION and GOTO table", false, (content) => {
      content.innerHTML = `<h3>${esc(p.winner)} (${winTbl.states} states)</h3>` + renderTable(agCols, agRows, {
        compact: true,
        scrollInside: true,
        monoCols: new Set(agCols),
      });
    });
    return card;
  }

  /* ---------- Extra DOT builders: annotated parse tree and DAG ---------- */
  function buildAnnotatedParseDot(root) {
    let counter = 0;
    const lines = [
      "digraph AnnotatedParseTree {",
      "  rankdir=TB;",
      '  graph [pad="0.17", nodesep="0.20", ranksep="0.25"];',
      '  node [fontname="Courier", fontsize=14, fontcolor="#000000", shape=box, style="rounded,filled", fillcolor="#ffffff", color="#000000", penwidth=1.3];',
      '  edge [color="#000000", penwidth=1.3, arrowhead=none];',
    ];
    function walk(node) {
      const id = `s${counter++}`;
      const attrs = node.attributes || {};
      const label = [node.symbol];
      if (node.is_terminal) {
        if (node.lexeme && node.lexeme !== node.symbol) label.push(node.lexeme);
      } else if (node.children.length === 0) {
        label.push("ε");
      }
      if (attrs.type) label.push(`type = ${attrs.type}`);
      if (attrs.value !== undefined) label.push("value = " + attrs.value);
      if (attrs.inType) label.push("in.type = " + attrs.inType);
      if (attrs.inValue !== undefined) label.push("in.value = " + attrs.inValue);
      if (attrs.inLoop !== undefined) label.push(`inLoop = ${attrs.inLoop}`);
      if (attrs.check === "failed") label.push("check failed:", attrs.check_detail);
      lines.push(`  ${id} [label="${dotLabelLines(label)}"];`);
      for (const child of node.children) {
        const childId = walk(child);
        lines.push(`  ${id} -> ${childId};`);
      }
      return id;
    }
    walk(root);
    lines.push("}");
    return lines.join("\n");
  }

  function buildDagDot(blocks) {
    const lines = [
      "digraph DAG {",
      "  rankdir=TB;",
      "  ordering=out;",
      '  graph [pad="0.17", nodesep="0.30", ranksep="0.35", fontname="Courier", fontsize=14];',
      '  node [fontname="Courier", fontsize=14, fontcolor="#000000", shape=box, style="rounded,filled", fillcolor="#ffffff", color="#000000", penwidth=1.3];',
      '  edge [color="#000000", penwidth=1.3, arrowhead=vee];',
    ];
    const grouped = blocks.length > 1;
    for (const block of blocks) {
      if (grouped) {
        lines.push(`  subgraph cluster_${block.block} {`, `    label="Block ${block.block}";`, '    color="#000000";');
      }
      for (const node of block.nodes) {
        const label = node.names.length ? [node.label, `(${node.names.join(", ")})`] : [node.label];
        lines.push(`    b${block.block}n${node.id} [label="${dotLabelLines(label)}"];`);
      }
      for (const node of block.nodes) {
        for (const child of node.children) {
          lines.push(`    b${block.block}n${node.id} -> b${block.block}n${child};`);
        }
      }
      if (grouped) lines.push("  }");
    }
    lines.push("}");
    return lines.join("\n");
  }

  function renderListing(codeLines) {
    if (!codeLines || codeLines.length === 0) {
      return `<div class="notice-box">No instructions.</div>`;
    }
    const text = codeLines
      .map((line) => (/^\S+:$/.test(line) ? line : `    ${line}`))
      .join("\n");
    return `<pre class="grammar-pre code-listing">${esc(text)}</pre>`;
  }

  /* ---------- Phase 4: Syntax ---------- */
  function renderPhase4(p) {
    if (p.status === "not_reached") {
      return makePhaseCard(p, "Aje nahi (not reached)", "Fix the earlier phase first.");
    }
    const firstError = p.errors && p.errors[0];
    const card = makePhaseCard(
      p,
      firstError ? `Ghalti (error): line ${firstError.line}` : "Your code is valid",
      firstError ? firstError.message : "The tokens follow the grammar, so they form a tree."
    );
    addDetail(card, "Parse tree", false, (content) => {
      if (!p.parse_tree) {
        content.innerHTML = `<div class="notice-box">Parse tree not reached.</div>`;
        return;
      }
      content.appendChild(createDiagramBox("Parse Tree", buildParseTreeDot(p.parse_tree), {
        searchPlaceholder: "Search node…",
        height: 520,
      }));
    });
    addDetail(card, "Stack, input and action", false, (content) => {
      const stepRows = p.steps.map((s) => ({
        Step: s.step,
        Stack: s.stack,
        "Remaining Input": s.input,
        Action: s.action,
      }));
      content.innerHTML = renderTable(
        ["Step", "Stack", "Remaining Input", "Action"],
        stepRows,
        { compact: true, scrollInside: true, monoCols: new Set(["Stack", "Remaining Input", "Action"]) }
      );
    });
    addDetail(card, "Symbol table", false, (content) => {
      content.innerHTML = renderSymbolTable(p.symbol_table, 4);
    });
    return card;
  }

  /* ---------- Phase 5: Semantic ---------- */
  function renderPhase5(p) {
    if (p.status === "not_reached") {
      return makePhaseCard(p, "Aje nahi (not reached)", "Fix the earlier phase first.");
    }
    const warningCount = p.warnings ? p.warnings.length : 0;
    const firstError = p.errors && p.errors[0];
    const okText = warningCount > 0
      ? `No errors, ${warningCount} warning${warningCount === 1 ? "" : "s"}`
      : "No errors";
    const card = makePhaseCard(
      p,
      firstError ? `Ghalti (error): line ${firstError.line}` : okText,
      firstError ? firstError.message : "Types, scopes and declarations are checked."
    );
    const sdd = p.sdd;
    addDetail(card, "SDD: grammar with semantic rules", false, (content) => {
      const attributeRows = sdd.attributes.map((a) => ({
        Attribute: a.name,
        Kind: a.kind,
        Meaning: a.meaning,
      }));
      const ruleRows = sdd.rules.map((r) => ({
        "No.": r.number,
        "Grammar rule": r.rule,
        "Semantic rules": { __html: r.semantic_rules.map(esc).join("<br>") },
      }));
      content.innerHTML =
        `<h3>Attributes (${esc(sdd.kind)})</h3>` +
        renderTable(["Attribute", "Kind", "Meaning"], attributeRows, { compact: true }) +
        `<h3>Rules</h3>` +
        renderTable(["No.", "Grammar rule", "Semantic rules"], ruleRows, { compact: true, scrollInside: true });
    });
    addDetail(card, "Annotated parse tree", false, (content) => {
      if (!sdd.annotated_parse_tree) {
        content.innerHTML = `<div class="notice-box">Annotated parse tree not reached.</div>`;
        return;
      }
      content.appendChild(createDiagramBox("Annotated Parse Tree", buildAnnotatedParseDot(sdd.annotated_parse_tree), {
        searchPlaceholder: "Search node or type…",
        height: 520,
      }));
    });
    addDetail(card, "Abstract syntax tree (AST)", false, (content) => {
      if (!p.annotated_ast) {
        content.innerHTML = `<div class="notice-box">AST not reached.</div>`;
        return;
      }
      content.appendChild(createDiagramBox("AST", buildAstDot(p.annotated_ast, false), {
        searchPlaceholder: "Search node…",
        height: 520,
      }));
    });
    addDetail(card, "Checks performed", false, (content) => {
      const resultText = { not_needed: "Not needed", fail: "Failed", warning: "Warning", pass: "Passed" };
      const categoryRows = p.checklist.map((grp) => ({
        Check: grp.category,
        Passed: grp.passed,
        Failed: grp.failed,
        Result: resultText[grp.status],
      }));
      content.innerHTML = renderTable(["Check", "Passed", "Failed", "Result"], categoryRows, { compact: true });
      addDetail(content, "Every check in detail", false, (inner) => {
        const detailRows = [];
        for (const grp of p.checklist) {
          for (const c of grp.checks) {
            detailRows.push({ Line: `L${c.line}`, Check: c.message, Result: resultText[c.result] });
          }
        }
        inner.innerHTML = renderTable(["Line", "Check", "Result"], detailRows, { compact: true });
      });
    });
    addDetail(card, "Symbol table", false, (content) => {
      content.innerHTML = renderSymbolTable(p.symbol_table, 5);
    });
    return card;
  }

  /* ---------- Tab 6: Intermediate code ---------- */
  function renderIntermediate(p) {
    if (p.status === "not_reached") {
      return makePhaseCard(p, "Aje nahi (not reached)", "Fix the earlier phase first.");
    }
    const card = makePhaseCard(p, `${p.chosen} chosen`, p.reason);
    const star = (form) => (p.chosen === form ? " ★" : "");
    const renamed = p.tac.some((line) => /[A-Za-z0-9_]@\d/.test(line))
      ? `<p class="choice-note">A name such as kul@2 means the second variable called kul, in an inner scope.</p>`
      : "";

    addDetail(card, "Comparison", false, (content) => {
      const rows = p.comparison.map((row) => ({
        _rowClass: row.form === p.chosen ? "winner-row" : "",
        Form: `${row.form}${star(row.form)}`,
        Size: row.size,
        Temporaries: row.temporaries,
        Calculations: row.calculations,
      }));
      content.innerHTML =
        renderTable(["Form", "Size", "Temporaries", "Calculations"], rows, { compact: true }) +
        `<h3>How the form is chosen</h3>` +
        renderTable(
          ["Order", "Your program has", "Form"],
          [
            { Order: 1, "Your program has": "Jumps: vekh, dohra, && or ||", Form: "TAC" },
            { Order: 2, "Your program has": "No jumps, but a repeated calculation", Form: "DAG" },
            { Order: 3, "Your program has": "Neither", Form: "Postfix" },
          ],
          { compact: true }
        ) +
        (p.verified
          ? `<p class="choice-note">✓ Verified: running the three-address code gives the same output as the interpreter.</p>`
          : `<p class="choice-note">✕ The three-address code gave a different output from the interpreter.</p>`);
    });
    addDetail(card, `Three-address code (TAC)${star("TAC")}`, false, (content) => {
      content.innerHTML = renderListing(p.tac) + renamed;
    });
    addDetail(card, `Directed acyclic graph (DAG)${star("DAG")}`, false, (content) => {
      const dag = p.dag;
      const saved = dag.calculations_after < dag.calculations_before;
      content.innerHTML =
        `<p class="choice-note">${saved
          ? `Repeated work is shared: ${dag.calculations_before} calculations become ${dag.calculations_after}.`
          : "No calculation is repeated, so there is nothing to share."}</p>`;
      if (dag.blocks.length) {
        content.appendChild(createDiagramBox("DAG", buildDagDot(dag.blocks), {
          searchPlaceholder: "Search node…",
          height: 520,
        }));
      }
      if (saved) {
        content.insertAdjacentHTML(
          "beforeend",
          `<h3>Three-address code from the DAG</h3>${renderListing(dag.reduced_tac)}`
        );
      }
    });
    addDetail(card, `Postfix${star("Postfix")}`, false, (content) => {
      content.innerHTML = renderListing(p.postfix) + renamed;
    });
    return card;
  }

  /* ---------- Tab 7: Output ---------- */
  function renderOutput(p) {
    if (p.status === "not_reached") {
      return makePhaseCard(p, "Aje nahi (not reached)", "Fix the earlier phase first.");
    }
    const firstError = p.errors && p.errors[0];
    const card = makePhaseCard(
      p,
      firstError ? `Ghalti (error): line ${firstError.line}` : "Program output",
      firstError ? firstError.message : "Vadhiya! Koi ghalti nahi (no errors)"
    );
    const terminalLines = firstError
      ? [...(p.output || []), `Ghalti (error): line ${firstError.line} - ${firstError.message}`]
      : (p.output && p.output.length ? p.output : ["(No output printed)"]);
    card.insertAdjacentHTML(
      "beforeend",
      `<div class="output-terminal">${esc(terminalLines.join("\n"))}</div>`
    );
    addDetail(card, "Final symbol table", false, (content) => {
      content.innerHTML = renderSymbolTable(p.symbol_table, 6);
    });
    return card;
  }

  /* ---------- Run Pipeline ---------- */
  async function runCode() {
    elRunBtn.disabled = true;
    try {
      const resp = await fetch("/api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: elEditor.value }),
      });
      if (!resp.ok) throw new Error(`Server returned ${resp.status}`);
      const run = await resp.json();
      lastRun = run;
      lrVisitedOnly = true;
      selectedLrStateLabel = null;
      selectedLrParser = run.phases[2].winner;
      run.failedTab = run.failed_phase === 6 ? 7 : run.failed_phase;
      run.tabs = [
        ...run.progress.slice(0, 5),
        { phase: 6, name: "Intermediate", status: run.intermediate.status },
        { phase: 7, name: "Output", status: run.progress[5].status },
      ];
      activePhase = 2;

      renderLeftOutputAndDiagnostics(run);
      renderProgressBar(run.tabs);

      const [p1, p2, p3, p4, p5, p6] = run.phases;
      elPhases.innerHTML = "";
      elPhases.append(
        renderPhase1(p1),
        renderPhase2(p2),
        renderPhase3(p3, p4),
        renderPhase4(p4),
        renderPhase5(p5),
        renderIntermediate({ ...run.intermediate, phase: 6 }),
        renderOutput({ ...p6, phase: 7 })
      );
      renderPhaseNavigation();
      syncOpenAllChoice();
    } catch (err) {
      elPhases.innerHTML = `<div class="inline-error-box">Failed to run compiler: ${esc(err.message)}</div>`;
    } finally {
      elRunBtn.disabled = false;
    }
  }

  async function tokenize() {
    const source = elEditor.value;
    elRunBtn.disabled = true;
    try {
      const response = await fetch("/api/tokenize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({code: source}),
      });
      if (!response.ok) throw new Error("Tokenization failed. Please retry.");
      const result = await response.json();
      if (source !== elEditor.value || document.body.dataset.screen !== "editor") return;
      showScreen("lexical");
      const host = document.getElementById("lexical");
      renderLexicalScreen(host, result);
      const parse = document.createElement("button");
      parse.className = "btn-primary";
      parse.textContent = "Parse Kariye! →";
      parse.disabled = result.errors.length > 0;
      parse.onclick = () => startSyntax(source);
      host.querySelector(".token-inspector").append(parse);
    } catch (error) {
      document.getElementById("status-left").textContent = error.message;
    } finally {
      elRunBtn.disabled = false;
    }
  }

  async function startSyntax(source) {
    showScreen("syntax");
    const host = document.getElementById("syntax");
    host.innerHTML = '<button class="back-lexical">← Tokens</button><h1>Syntax Analyzer</h1><div>Building parsers…</div>';
    host.querySelector("button").onclick = () => showScreen("lexical");
    const panel = host.lastElementChild;
    try {
      const response = await fetch("/api/syntax", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({code: source}),
      });
      if (!response.ok) throw new Error("Could not build parsers. Return to Tokens and retry.");
      const data = await response.json();
      if (!panel.isConnected) return;
      panel.innerHTML = diagnosticsPanel(data.errors);
      if (!data.parsers) return;
      const grammar = document.createElement("section");
      grammar.className = "grammar-overview";
      grammar.innerHTML = `<h2>Grammar for this program</h2>
        <pre>${esc(renderGrammarGroupedText(data.grammar))}</pre>`;
      const rows = Object.entries(data.parsers).map(([name, parser]) => ({
        Parser: name, States: parser.automaton?.state_count ?? "—", Entries: parser.entries,
        Conflicts: parser.conflict_count, Steps: parser.run?.steps.length ?? "—",
        Result: name === data.winner ? {__html:'<span class="best-label">Recommended</span>'} : parser.run?.status ?? "Conflict",
        _rowClass: name === data.winner ? "winner-row" : "",
      }));
      const comparison = document.createElement("section");
      comparison.className = "comparison";
      comparison.innerHTML = renderTable(["Parser","States","Entries","Conflicts","Steps","Result"], rows);
      const best = data.recommendation;
      if (best) {
        comparison.insertAdjacentHTML("afterbegin", `<aside class="recommended">
          <div><b>Recommended parser</b><h2>${esc(best.name)}</h2></div>
          <div><strong>✓ Accepted · 0 conflicts · ${best.steps} steps · ${best.entries} entries</strong>
          <p>${esc(best.reason)}</p></div></aside>`);
      }
      const tabs = document.createElement("nav");
      const work = document.createElement("section");
      work.className = "parser-work";
      tabs.className = "parser-tabs";
      tabs.setAttribute("aria-label", "Grammar and parsers");
      const tools = document.createElement("div");
      tools.className = "syntax-tools";
      const selected = document.createElement("section");
      selected.className = "parser-selection";
      const dialog = document.createElement("dialog");
      dialog.setAttribute("aria-label", "Active Grammar");
      dialog.innerHTML = '<form method="dialog"><button>Close ×</button></form>';
      dialog.append(grammar);
      const button = document.createElement("button");
      button.textContent = "Active Grammar";
      button.onclick = () => dialog.showModal();
      tools.append(button, dialog);
      const card = document.createElement("section");
      card.className = "parser-card";
      card.append(tabs, selected, work);
      panel.append(tools, comparison, card);
      for (const [name, parser] of Object.entries(data.parsers)) {
        const tab = document.createElement("button");
        const count = parser.conflict_count;
        const passed = parser.run?.status === "passed";
        const status = count ? count + (count === 1 ? " conflict" : " conflicts")
          : !passed ? "Syntax error" : parser.automaton ? parser.automaton.state_count + " states" : "Accepted";
        tab.innerHTML = `<b>${esc(name)}${name === data.winner ? ' <span aria-label="Recommended">★</span>' : ""}</b>
          <small class="${passed ? "ok" : "failed"}">${passed ? "✓" : "×"} ${esc(status)}</small>`;
        tab.onclick = () => {
          for (const other of tabs.children) other.setAttribute("aria-pressed", String(other === tab));
          const reason = name === data.winner ? "Recommended · " + best.reason
            : count ? (parser.automaton ? "Open DFA to inspect the conflicting actions." : "Conflicting table entries prevent parsing.")
            : passed ? "Accepted without conflicts." : "The input contains a syntax error.";
          const heading = count ? "Fails · " + status : name + " selected";
          selected.innerHTML = `<h2>${esc(heading)}</h2><p>${esc(reason)}</p>`;
          renderParserSteps(work, name, data, source);
        };
        tabs.append(tab);
      }
      const defaultIndex = Object.keys(data.parsers).indexOf(data.winner);
      tabs.children[Math.max(0, defaultIndex)].click();
    } catch (error) {
      panel.textContent = error.message;
    }
  }

  function actionTable(parser) {
    const rows = parser.automaton.states.map(({label}) => ({
      State: label, ...parser.action[label], ...parser.goto[label],
    }));
    const byState = new Map(rows.map(row => [row.State, row]));
    for (const conflict of parser.conflicts) {
      const row = byState.get(conflict.state);
      const actions = row[conflict.terminal];
      row[conflict.terminal] = {
        __html: `<mark class="action-conflict" title="${esc(conflict.reason)}">⚠ ${esc(actions)}</mark>`
      };
    }
    return renderTable(["State", ...parser.terminals, ...parser.non_terminals], rows, {scrollInside:true});
  }

  function renderParserSteps(work, name, data, source) {
    work.replaceChildren();
    const parser = data.parsers[name];
    const run = parser.run;
    let number = 0;
    function step(title, build) {
      const row = addDetail(work, title, false, build);
      row.classList.add("parser-step");
      const badge = document.createElement("span");
      badge.textContent = ++number;
      row.querySelector("summary").prepend(badge);
    }
    function textStep(title, value) {
      step(title, content => {
        content.innerHTML = "<pre>" + esc(value) + "</pre>";
      });
    }
    function setsStep(sets) {
      step("FIRST and FOLLOW", content => {
        content.innerHTML = renderTable(["non_terminal","first","follow"], sets.table);
      });
    }
    function transformation(title, changes, result, empty) {
      step(title, content => {
        content.innerHTML = changes.length ? changes.map(change =>
          `<article class="rewrite"><div><b>Before</b><pre>${esc(change.before.join("\n"))}</pre></div>
          <p>${esc(change.why)}</p><div><b>After</b><pre>${esc(change.after.join("\n"))}</pre></div></article>`
        ).join("") : `<p>${esc(empty)}</p>`;
        addDetail(content, "Resulting grammar", false, box => {
          box.innerHTML = "<pre>" + esc(renderGrammarGroupedText(result)) + "</pre>";
        });
      });
    }
    step("Ambiguity check", content => {
      const proof = data.ambiguity;
      content.innerHTML = proof.conflicts
        ? "<p>The table is inconclusive about ambiguity.</p>"
        : "<p><strong>✓ Unambiguous program grammar</strong></p>";
      if (!proof.left) {
        content.insertAdjacentHTML("beforeend", "<p>The syntax error prevents a complete derivation for this input.</p>");
        return;
      }
      addDetail(content, "Parse tree · original productions", false, box => {
        box.append(createDiagramBox("Grammar tree", buildParseTreeDot(data.parsers["CLR(1)"].run.parse_tree), {height:470}));
      });
      for (const [label, rows] of [["Leftmost derivation (LMD)",proof.left],["Rightmost derivation (RMD)",proof.right]]) {
        addDetail(content, label, false, box => {
          box.innerHTML = renderTable(["Production","Result"], rows, {scrollInside:true});
        });
      }
    });
    if (name === "LL(1)") {
      transformation("Left recursion", data.recursion, data.ll.step_2_left_recursion_removed,
        "No production starts with its own left-hand symbol. Direct left recursion is absent.");
      transformation("Left factoring", data.factoring, data.ll.step_3_left_factored,
        "Compared the first symbols of alternatives for each nonterminal. No two share a nonempty prefix, so no factoring is needed.");
      setsStep(parser.sets);
      step("LL(1) predictive table", content => {
        const rows = parser.non_terminals.map(nt => ({Symbol:nt, ...parser.table[nt]}));
        content.innerHTML = renderTable(["Symbol", ...parser.terminals], rows, {scrollInside:true});
      });
    } else {
      if (name === "SLR(1)") setsStep(data.sets);
      textStep("Augmented Grammar", data.augmented.map((rule,i) => i + ". " + rule).join("\n"));
      const canonical = name === "LALR(1)" ? data.parsers["CLR(1)"] : parser;
      function dfaStep(table) {
        step(table.name === name ? "DFA" : "CLR DFA", content => {
          addDetail(content, "Initial closure I₀", false, box => {
            box.innerHTML = "<pre>" + esc(table.automaton.states[0].items.join("\n")) + "</pre>";
          });
          selectedLrParser = table.name;
          selectedLrStateLabel = null;
          if (!table.run) {
            const picker = document.createElement("select");
            picker.setAttribute("aria-label", "Conflict state");
            for (const state of Object.keys(table.conflict_paths)) {
              picker.add(new Option("DFA path to " + state, state));
            }
            const graph = document.createElement("div");
            const message = document.createElement("div");
            message.className = "inline-error-box";
            content.append(picker, graph, message);
            picker.onchange = () => {
              const state = picker.value;
              const edgeRows = table.conflict_paths[state];
              const states = new Set(["I0", ...edgeRows.map(edge => edge.to)]);
              const dot = buildLrDfaDot(table.automaton, states, state, true, {states, edgeRows});
              const box = createDiagramBox("DFA path to " + state, dot, {height:420});
              box.classList.add("item-dfa");
              graph.replaceChildren(box);
              message.textContent = table.conflicts.filter(c => c.state === state)
                .map(c => c.reason).join("\n");
            };
            picker.onchange();
            return;
          }
          lrShowAll = false;
          const diagram = document.createElement("div");
          content.append(diagram);
          renderLrSection(diagram, {guided:true, winner:table.name, parsers:data.parsers}, table.run);
          addDetail(content, "Completed items", false, box => {
            box.innerHTML = renderTable(["State","Item"], table.completed, {scrollInside:true});
          });
        });
      }
      dfaStep(canonical);
      if (name === "LALR(1)") {
        step("CLR(1) table", content => { content.innerHTML = actionTable(canonical); });
        step("Merge cores", content => {
          content.innerHTML = renderTable(["CLR","LALR","Items"], parser.merges, {scrollInside:true});
        });
        dfaStep(parser);
      }
      step("ACTION / GOTO", content => { content.innerHTML = actionTable(parser); });
    }
    if (!run && !parser.automaton) {
      const conflicts = document.createElement("div");
      conflicts.className = "inline-error-box";
      conflicts.textContent = parser.conflicts.map(c => c.reason).join("\n") +
        "\nConflicts prevent deterministic stack execution and tree generation.";
      work.append(conflicts);
    } else if (run) {
      step("Stack", content => {
        content.innerHTML = renderTable(["stack","input","action"], run.steps, {scrollInside:true});
      });
    }
    const generate = document.createElement("button");
    generate.className = "btn-primary generate-tree";
    generate.textContent = "Generate Parse Tree";
    const tree = document.createElement("section");
    tree.className = "generated-tree";
    generate.onclick = () => {
      const title = document.createElement("h2");
      title.textContent = name + " · Parse tree";
      tree.replaceChildren(title, createDiagramBox(name, buildParseTreeDot(run.parse_tree), {height:560}));
      const next = document.createElement("button");
      next.className = "btn-primary generate-tree";
      next.textContent = "Semantic Analysis Kariye! →";
      next.onclick = () => startSemantic(source, name, tree);
      tree.append(next);
      tree.scrollIntoView({block:"start"});
    };
    generate.disabled = run?.status !== "passed";
    work.append(generate, tree);
  }

  async function startSemantic(source, name, tree) {
    const host = document.getElementById("syntax");
    const previous = [...host.childNodes];
    host.innerHTML = '<button class="back-lexical">← Syntax</button><h1>Semantic Analyzer</h1><section>Checking…</section>';
    const panel = host.lastElementChild;
    const backToSyntax = () => {
      host.replaceChildren(...previous);
      showScreen("syntax");
      tree.scrollIntoView({block:"start"});
    };
    showScreen("semantic", backToSyntax);
    host.querySelector("button").onclick = backToSyntax;
    try {
      const response = await fetch("/api/semantic", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({code:source, parser:name}),
      });
      if (!response.ok) throw new Error("Return to Syntax and generate a successful parse tree.");
      const data = await response.json();
      if (!panel.isConnected) return;
      const rows = Object.entries(data.rules).map(([rule, action]) => ({
        Production:rule, "Semantic rules":action,
      }));
      panel.className = "semantic-view";
      panel.innerHTML = diagnosticsPanel(data.errors, data.warnings) +
        `<h2>1. Syntax-directed definition · ${esc(data.parser)}</h2>
        <p>Inherited attributes pass context down. Synthesized results carry types and values up.</p>` +
        renderTable(["Production","Semantic rules"], rows) +
        '<button class="btn-primary generate-tree">Generate Annotated Parse Tree</button><section></section>';
      const output = panel.lastElementChild;
      const generate = panel.querySelector(".generate-tree");
      generate.onclick = () => {
        generate.style.display = "none";
        output.innerHTML = `<h2>2. Annotated parse tree · ${esc(name)}</h2><p>${esc(data.note)}</p>`;
        output.append(createDiagramBox("Annotated parse tree", buildAnnotatedParseDot(data.tree), {height:540}));
        output.insertAdjacentHTML("beforeend", "<h2>3. Semantic checks</h2>");
        for (const group of data.checklist) {
          const title = group.category + " · " + group.passed + " passed · " + group.failed + " failed" +
            (group.warnings ? " · " + group.warnings + " warnings" : "");
          addDetail(output, title, false, box => {
            const checks = group.checks.map(c => ({Line:c.line, Check:c.message, Result:c.result}));
            box.innerHTML = renderTable(["Line","Check","Result"], checks, {emptyText:"No checks needed."});
          });
        }
        output.insertAdjacentHTML("beforeend", "<h2>4. Updated symbol table</h2>" +
          renderSymbolTable(data.symbol_table, "semantic"));
        if (!data.errors.length) {
          generationControl(output, "AST", source, name);
          output.insertAdjacentHTML("beforeend", "<h2>5. Three-address code · Unpatched</h2>" +
            (data.has_jumps ? "<p>Each _ marks a jump destination to fill in Phase 4.</p>" : "") +
            numberedTac(data.tac));
        }
        const next = document.createElement("button");
        next.className = "btn-primary generate-tree";
        next.textContent = "Intermediate Code Banaiye! →";
        next.disabled = data.errors.length > 0;
        next.onclick = () => startIcg(source, name, backToSyntax, next);
        output.append(next);
        output.scrollIntoView({block:"start"});
      };
    } catch (error) {
      panel.textContent = error.message;
    }
  }

  function numberedTac(lines) {
    return renderListing(lines.map((line, index) => index + "   " + line));
  }

  function generationControl(card, kind, source, name) {
      const row = document.createElement("div");
      row.className = "icg-generation";
      const title = document.createElement("h3");
      title.textContent = kind === "AST" ? "Abstract syntax tree" : "Directed acyclic graph";
      const button = document.createElement("button");
      button.className = "btn-primary generate-tree";
      const box = document.createElement("section");
      box.className = "generated-tree";
      row.append(title, button);
      card.append(row, box);
      button.textContent = "Generate " + kind;
      button.onclick = async () => {
        button.disabled = true;
        try {
          const response = await fetch(kind === "AST" ? "/api/semantic/ast" : "/api/icg/dag", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body:JSON.stringify({code:source, parser:name}),
          });
          if (!response.ok) throw new Error("Could not generate " + kind + ". Please retry.");
          const graph = await response.json();
          if (!box.isConnected) return;
          if (kind === "DAG" && !graph.length) return box.replaceChildren("No expressions to display.");
          const dot = kind === "AST" ? buildAstDot(graph, false) : buildDagDot(graph);
          box.replaceChildren(createDiagramBox(kind, dot, {height:500}));
          box.scrollIntoView({block:"start"});
        } catch (error) {
          box.textContent = error.message;
        } finally {
          button.disabled = false;
        }
      };
  }

  async function startIcg(source, name, backToSyntax, next) {
    const host = document.getElementById("syntax");
    const previous = [...host.childNodes];
    const backToSemantic = () => {
      host.replaceChildren(...previous);
      showScreen("semantic", backToSyntax);
      next.scrollIntoView({block:"end"});
    };
    host.innerHTML = '<button class="back-lexical">← Semantic</button><h1>Intermediate Code Generation</h1><section class="parser-card">Generating…</section>';
    host.querySelector("button").onclick = backToSemantic;
    showScreen("icg", backToSyntax, backToSemantic);
    const card = host.lastElementChild;
    try {
      const response = await fetch("/api/icg", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({code:source, parser:name}),
      });
      const data = await response.json();
      if (!card.isConnected) return;
      if (!response.ok) throw new Error(data.detail || "Could not generate intermediate code.");
      card.replaceChildren();
      let number = 0;
      function group(title) {
        const heading = document.createElement("h2");
        heading.textContent = title;
        card.append(heading);
      }
      function step(title, build) {
        const row = addDetail(card, title, false, build);
        row.classList.add("parser-step");
        const badge = document.createElement("span");
        badge.textContent = ++number;
        row.querySelector("summary").prepend(badge);
      }
      group("Tree-based representation · " + name);
      generationControl(card, "DAG", source, name);
      group("Linear representation");
      step("Postfix notation", box => { box.innerHTML = renderListing(data.postfix); });
      group("Backpatching of TAC");
      const lines = [...data.tac];
      if (data.exit_address !== null) lines.push("End of program");
      card.insertAdjacentHTML("beforeend", numberedTac(lines));
      if (data.patches.length) {
        addDetail(card, "Resolved jumps (" + data.patches.length + ")", false, box => {
          box.innerHTML = renderTable(["Instruction", "Before", "Destination"], data.patches.map(p => ({
            Instruction:p.site, Before:"goto _", Destination:"goto " + p.target,
          })));
        });
      } else {
        card.insertAdjacentHTML("beforeend", '<p class="choice-note">No jumps to patch. The TAC is unchanged.</p>');
      }
      addDetail(card, "Seven TAC forms", false, box => {
        box.innerHTML = renderTable(["Form","Notation"], [
          ["Binary operation", "x = y op z"], ["Unary operation", "x = op z"],
          ["Copy", "x = y"], ["Conditional jump", "if (x relop y) goto label"],
          ["Unconditional jump", "goto label"], ["Indexed access", "A[i] = x  or  x = A[i]"],
          ["Pointers", "x = *p  or  y = &x"],
        ].map(([Form, Notation]) => ({Form, Notation}))) +
          '<p class="choice-note">Arrays and pointers are reference examples only. PunjabiLang does not support them.</p>';
      });
      group("TAC in memory");
      const tables = document.createElement("div");
      tables.className = "memory-tables";
      card.append(tables);
      const operands = ["Operator", "op1", "op2"];
      function storage(title, columns, rows) {
        const box = document.createElement("section");
        box.innerHTML = "<h3>" + esc(title) + "</h3>" + renderTable(columns, rows, {emptyText:"No instructions."});
        tables.append(box);
      }
      storage("Quadruples", ["M.A.", ...operands, "Result"], data.quadruples.map(row => ({
        "M.A.":row.index, Operator:row.operator, op1:row.op1, op2:row.op2, Result:row.result,
      })));
      storage("Triples", ["M.A.", ...operands], data.triples.map(row => ({
        "M.A.":row.index, Operator:row.operator, op1:row.op1, op2:row.op2,
      })));
      storage("Indirect triples", ["M.A.", "Ref."], data.pointers.map(row => ({
        "M.A.":row.pointer, "Ref.":row.triple,
      })));
      card.insertAdjacentHTML("beforeend", '<p class="choice-note">M.A. = memory address · op1 and op2 = operands · Ref. = triple address</p>');
    } catch (error) {
      card.textContent = error.message;
    }
  }

  function renderLexicalScreen(host, result) {
    const rows = result.tokens.map((token, index) => ({
      Lexeme: {__html: `<button data-token="${index}">${esc(token.lexeme)}</button>`},
      "Token Type": tokenTypeLabel(token.token_type),
      Line: token.line,
      Column: token.column,
    }));
    const diagnostics = diagnosticsPanel(result.errors);
    host.innerHTML = "<h1>Lexical Analyzer</h1>" + diagnostics
      + `<div class="lexical-layout"><section><h2>Tokens (${rows.length})</h2>`
      + renderTable(["Lexeme", "Token Type", "Line", "Column"], rows, {compact:true})
      + '</section><section class="token-inspector"><h2><label for="token-select">Token DFA</label></h2>'
      + '<select id="token-select"></select><div id="token-graph">No tokens to inspect.</div>'
      + "<h2>Symbol table</h2>" + renderSymbolTable(result.symbol_table, 1)
      + "</section></div>";
    const graph = host.querySelector("#token-graph");

    const picker = host.querySelector("#token-select");
    picker.hidden = !rows.length;
    result.tokens.forEach((token, index) => {
      const label = `${index + 1}. ${token.lexeme}`;
      picker.add(new Option(label, String(index)));
    });
    picker.onchange = () => inspect(picker.selectedIndex);
    const buttons = host.querySelectorAll("[data-token]");
    function inspect(index) {
      picker.selectedIndex = index;
      host.querySelector(".winner-row")?.classList.remove("winner-row");
      buttons[index].closest("tr").classList.add("winner-row");
      const token = result.tokens[index];
      const characters = Array.from(token.lexeme);
      const trace = document.createElement("div");
      trace.className = "token-trace";
      trace.tabIndex = 0;
      token.path.forEach((state, step) => {
        if (step > 0) {
          const edge = document.createElement("span");
          edge.className = "trace-edge";
          const character = characters[step - 1];
          edge.textContent = character === " " ? "space" : character === "\t" ? "tab" : character;
          trace.append(edge);
        }
        const node = document.createElement("span");
        node.className = "trace-state";
        node.textContent = "S" + state;
        node.title = step === 0 ? "Start" : "Step " + step;
        trace.append(node);
      });
      const caption = document.createElement("p");
      const lookup = keywordSet.has(token.token_type) ? "id → Keyword" : tokenTypeLabel(token.token_type);
      caption.textContent = `${token.lexeme} · ${lookup}`;
      const location = document.createElement("small");
      location.textContent = ` · Line ${token.line}, column ${token.column}`;
      caption.append(location);
      graph.replaceChildren(caption, trace);
    }
    for (const button of buttons) {
      button.onclick = () => {
        inspect(Number(button.dataset.token));
        picker.scrollIntoView({block: "nearest"});
        graph.scrollIntoView({block: "nearest"});
      };
    }
    if (rows.length) inspect(0);
  }

  function updateProgress(screen, backToSyntax, backToSemantic) {
    const nav = document.getElementById("phase-progress");
    const steps = nav.querySelectorAll("button");
    const current = {editor:0, lexical:0, syntax:1, semantic:2, icg:3}[screen];
    if (current === undefined) return;
    const revisit = [() => showScreen("lexical"), backToSyntax, backToSemantic];
    nav.firstElementChild.textContent = `Phase ${current + 1} of ${steps.length}`;
    steps.forEach((button, index) => {
      button.disabled = index >= current;
      button.onclick = index < current ? revisit[index] : null;
      if (index === current) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
    });
  }

  function showScreen(screen, backToSyntax, backToSemantic) {
    // Later guided phases reuse the syntax panel and restore previous views on Back.
    document.body.dataset.screen = ["semantic", "icg"].includes(screen) ? "syntax" : screen;
    updateProgress(screen, backToSyntax, backToSemantic);
    document.querySelector(".app-shell").scrollTop = 0;
    document.getElementById("status-left").textContent = {
      welcome: "Jee Aayan Nu!", editor: "Source editor", lexical: "Lexical Analyzer",
      compiler: "Parsing…", syntax: "Syntax Analyzer", semantic: "Semantic Analyzer",
      icg: "Intermediate Code Generation",
    }[screen];
    document.getElementById("status-right").textContent = "";
    elEditor.readOnly = screen === "compiler";
    if (screen === "editor") {
      lastRun = null;
      syncEditor();
      elEditor.focus();
    }
  }

  async function loadExample(name) {
    const previous = elEditor.value;
    const resp = await fetch(`/api/examples/${encodeURIComponent(name)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    if (previous !== elEditor.value || elExample.value !== name) return;
    elEditor.value = data.code;
    if (elFileTab) elFileTab.textContent = name;
    syncEditor();
  }

  async function init() {
    const savedTheme = localStorage.getItem("punjabi-theme");
    const initialTheme = savedTheme === "dark" ? "dark" : "light";
    document.documentElement.dataset.theme = initialTheme;
    if (elTheme) {
      elTheme.textContent = initialTheme === "dark" ? "Light theme" : "Dark theme";
      elTheme.addEventListener("click", () => {
        const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        document.documentElement.dataset.theme = next;
        localStorage.setItem("punjabi-theme", next);
        elTheme.textContent = next === "dark" ? "Light theme" : "Dark theme";
      });
    }
    elEditor.addEventListener("input", syncEditor);
    elEditor.addEventListener("scroll", syncEditor);
    elEditor.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        elRunBtn.click();
      }
    });
    document.addEventListener("keydown", (e) => {
      if (document.getElementById("guide").open || document.body.dataset.screen !== "compiler" || !lastRun || document.activeElement === elEditor) return;
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      const reachedCount = getReachedCount();
      if (e.key === "ArrowLeft" && activePhase > 1) setActivePhase(activePhase - 1);
      if (e.key === "ArrowRight" && activePhase < reachedCount) setActivePhase(activePhase + 1);
    });
    document.getElementById("start-btn").onclick = () => showScreen("editor");
    const openGuide = () => document.getElementById("guide").showModal();
    document.getElementById("guide-btn").onclick = openGuide;
    document.getElementById("welcome-guide").onclick = openGuide;
    document.getElementById("edit-btn").onclick = () => showScreen("editor");
    elRunBtn.addEventListener("click", tokenize);
    elExample.addEventListener("change", () => loadExample(elExample.value));

    try {
      const [staticResp, exResp] = await Promise.all([
        fetch("/api/keywords"),
        fetch("/api/examples"),
      ]);
      staticData = await staticResp.json();
      keywordSet = new Set(staticData.keywords || []);
      const exData = await exResp.json();
      elExample.innerHTML = "";
      const programLabels = {
        "chai_naan.punj": "Chai Naan",
        "garmi.punj": "Garmi",
        "loop.punj": "Loop",
        "faisla.punj": "Faisla",
        "scope.punj": "Scope",
        "murabba.punj": "Murabba",
      };
      const errorLabels = {
        "error_lexical.punj": "Lexical",
        "error_syntax.punj": "Syntax",
        "error_semantic.punj": "Semantic",
        "error_runtime.punj": "Runtime",
      };
      const programs = document.createElement("optgroup");
      programs.label = "Programs";
      const errors = document.createElement("optgroup");
      errors.label = "Errors";
      for (const item of exData.examples) {
        const opt = document.createElement("option");
        opt.value = item.name;
        opt.textContent = programLabels[item.name] || errorLabels[item.name] || item.name;
        if (programLabels[item.name]) programs.appendChild(opt);
        else if (errorLabels[item.name]) errors.appendChild(opt);
        else elExample.appendChild(opt);
      }
      elExample.prepend(errors);
      elExample.prepend(programs);
      const prompt = new Option("Choose a sample", "", true, true);
      prompt.disabled = true;
      elExample.prepend(prompt);
      elExample.value = "";
      syncEditor();
    } catch (err) {
      document.getElementById("status-left").textContent = err.message;
    } finally {
      elRunBtn.disabled = false;
    }
  }

  init();
})();
