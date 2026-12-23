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
    if (status === "passed" || status === "pass") return "Passed";
    if (status === "passed_with_warnings" || status === "warning") return "Warning";
    if (status === "failed" || status === "fail") return "Failed";
    if (status === "not_needed") return "Not needed";
    return "Not reached";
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

  function renderSymbolTable(st) {
    if (!st) {
      return `<div class="notice-box">Symbol table not reached.</div>`;
    }
    if (st.message) {
      return `<div class="notice-box">${esc(st.message)}</div>`;
    }
    return renderTable(st.columns, st.rows, {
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
    btnIn.textContent = "Zoom +";

    const btnOut = document.createElement("button");
    btnOut.type = "button";
    btnOut.textContent = "Zoom −";

    const btnFit = document.createElement("button");
    btnFit.type = "button";
    btnFit.textContent = "Fit";

    const btnReset = document.createElement("button");
    btnReset.type = "button";
    btnReset.textContent = "100%";

    const searchInput = document.createElement("input");
    searchInput.type = "text";
    searchInput.placeholder = options.searchPlaceholder || "Search node…";
    searchInput.setAttribute("aria-label", `Search ${title}`);

    const searchCount = document.createElement("span");
    searchCount.className = "muted-note";

    if (options.extraControls) {
      for (const el of options.extraControls) toolbar.appendChild(el);
    }
    toolbar.append(btnIn, btnOut, btnFit, btnReset, searchInput, searchCount);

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
      const bb = svgEl.getBBox ? svgEl.getBBox() : { width: svgEl.clientWidth, height: svgEl.clientHeight };
      const w = bb.width || parseFloat(svgEl.getAttribute("width")) || 400;
      const h = bb.height || parseFloat(svgEl.getAttribute("height")) || 300;
      const pad = 24;
      const s = Math.min((vw - pad) / Math.max(w, 1), (vh - pad) / Math.max(h, 1), 1.2);
      scale = Math.max(0.15, Math.min(2.5, s));
      tx = (vw - w * scale) / 2;
      ty = (vh - h * scale) / 2;
      applyTransform();
    }

    function zoomBy(factor) {
      const vw = viewport.clientWidth || 700;
      const vh = viewport.clientHeight || 360;
      const cx = vw / 2;
      const cy = vh / 2;
      const newScale = Math.max(0.15, Math.min(4, scale * factor));
      const ratio = newScale / scale;
      tx = cx - (cx - tx) * ratio;
      ty = cy - (cy - ty) * ratio;
      scale = newScale;
      applyTransform();
    }

    btnIn.addEventListener("click", () => zoomBy(1.25));
    btnOut.addEventListener("click", () => zoomBy(0.8));
    btnFit.addEventListener("click", fitToView);
    btnReset.addEventListener("click", () => {
      scale = 1;
      tx = 16;
      ty = 16;
      applyTransform();
    });

    // Pan with drag
    let dragging = false;
    let startX = 0;
    let startY = 0;
    viewport.addEventListener("mousedown", (e) => {
      if (e.target.closest("g.node")) return;
      dragging = true;
      startX = e.clientX - tx;
      startY = e.clientY - ty;
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      tx = e.clientX - startX;
      ty = e.clientY - startY;
      applyTransform();
    });
    window.addEventListener("mouseup", () => {
      dragging = false;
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
      if (firstHit && options.onNodeClick) {
        const key = firstHit.querySelector("title")?.textContent || "";
        options.onNodeClick(key);
      }
    });

    ensureViz().then((viz) => {
      if (!viz) {
        canvas.innerHTML = `<div style="padding:12px;color:#991b1b;">Viz.js failed to load offline.</div>`;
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
        requestAnimationFrame(fitToView);
      } catch (err) {
        canvas.innerHTML = `<div style="padding:12px;color:#991b1b;">Diagram error: ${esc(err.message)}</div>`;
      }
    });

    return box;
  }

  /* ---------- DOT Builders ---------- */
  function buildLexerDfaDot(dfa) {
    const lines = [
      "digraph LexerDFA {",
      '  rankdir=LR;',
      '  node [fontname="system-ui", fontsize=14, shape=circle, color="#4472C4", penwidth=1.5];',
      '  edge [fontname="system-ui", fontsize=14, color="#475569"];',
      '  __start [shape=point, width=0.12];',
      `  __start -> S${dfa.start_state};`,
    ];
    for (const st of dfa.states) {
      const label = st.is_accepting ? `S${st.state}\\n(${st.accepts})` : `S${st.state}`;
      let shape = st.is_accepting ? "doublecircle" : "circle";
      let fill = "#ffffff";
      let color = "#4472C4";
      if (st.category === "error") {
        fill = "#fdecec";
        color = "#991b1b";
      } else if (st.category === "ignored") {
        fill = "#f3f4f6";
        color = "#6b7280";
      } else if (st.is_accepting) {
        fill = "#eaf7ee";
        color = "#166534";
      }
      lines.push(
        `  S${st.state} [shape=${shape}, style=filled, fillcolor="${fill}", color="${color}", label="${escDot(label)}"];`
      );
    }
    for (const edge of dfa.edges) {
      const lbl =
        edge.labels.length > 4
          ? `${edge.labels.length} classes`
          : edge.labels.join(", ");
      lines.push(
        `  S${edge.from} -> S${edge.to} [label="${escDot(lbl)}"];`
      );
    }
    lines.push("}");
    return lines.join("\n");
  }

  function buildLrDfaDot(automaton, visitedSet, errorState, visitedOnly) {
    const showSet = new Set();
    for (const st of automaton.states) {
      if (!visitedOnly || visitedSet.size === 0 || visitedSet.has(st.label)) {
        showSet.add(st.label);
      }
    }
    const lines = [
      "digraph LRDFA {",
      "  rankdir=LR;",
      '  node [fontname="system-ui", fontsize=14, shape=box, style="rounded,filled", margin="0.14,0.08"];',
      '  edge [fontname="system-ui", fontsize=14, color="#475569"];',
      '  __start [shape=point, width=0.12];',
    ];
    if (showSet.has("I0")) {
      lines.push("  __start -> I0;");
    }
    for (const st of automaton.states) {
      if (!showSet.has(st.label)) continue;
      let fill = "#ffffff";
      let color = "#64748b";
      let pen = "1.2";
      if (errorState && st.label === errorState) {
        fill = "#fdecec";
        color = "#991b1b";
        pen = "2.5";
      } else if (visitedSet.has(st.label)) {
        fill = "#e8effa";
        color = "#4472c4";
        pen = "2.2";
      }
      lines.push(
        `  ${st.label} [fillcolor="${fill}", color="${color}", penwidth=${pen}, label="${escDot(st.label)}"];`
      );
    }
    for (const edge of automaton.edges) {
      if (!showSet.has(edge.from) || !showSet.has(edge.to)) continue;
      lines.push(
        `  ${edge.from} -> ${edge.to} [label="${escDot(edge.symbol)}"];`
      );
    }
    lines.push("}");
    return lines.join("\n");
  }

  function buildParseTreeDot(root) {
    let counter = 0;
    const lines = [
      "digraph ParseTree {",
      "  rankdir=TB;",
      '  node [fontname="system-ui", fontsize=14, shape=box, style="rounded,filled", fillcolor="#ffffff", color="#4472C4"];',
      '  edge [color="#64748b", arrowhead=none];',
    ];
    function walk(node) {
      const id = `pt${counter++}`;
      if (node.is_terminal) {
        const lbl =
          node.lexeme && node.lexeme !== node.symbol
            ? `${node.symbol}\n${node.lexeme}`
            : node.symbol;
        lines.push(
          `  ${id} [fillcolor="#e8effa", color="#325aa3", label="${escDot(lbl)}"];`
        );
      } else {
        const lbl = node.children.length === 0 ? `${node.symbol}\nε` : node.symbol;
        lines.push(`  ${id} [fillcolor="#f5f7fa", label="${escDot(lbl)}"];`);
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
    let counter = 0;
    const lines = [
      "digraph AST {",
      "  rankdir=TB;",
      '  node [fontname="system-ui", fontsize=14, shape=box, style="rounded,filled", fillcolor="#ffffff", color="#4472C4"];',
      '  edge [color="#64748b", arrowhead=vee];',
    ];
    function walk(node) {
      const id = `a${counter++}`;
      const k = node.kind;
      let lbl = k;
      let fill = "#ffffff";
      let color = "#4472c4";

      if (k === "Decl") lbl = `Decl: ${node.declared_type} ${node.name}`;
      else if (k === "Assign") lbl = `Assign: ${node.name}`;
      else if (k === "BinaryOp") lbl = `Op: ${node.operator}`;
      else if (k === "UnaryOp") lbl = `Unary: ${node.operator}`;
      else if (k === "Identifier") lbl = `id: ${node.name}`;
      else if (k === "Literal") lbl = `lit: ${node.raw_lexeme || node.value}`;
      else if (k === "Break") lbl = "ruk (break)";

      if (annotated && node.data_type) {
        lbl += `\n[${node.data_type}]`;
        if (node.data_type === "error") {
          fill = "#fdecec";
          color = "#991b1b";
        } else if (node.scope) {
          lbl += `\n${node.scope}`;
          fill = "#eaf7ee";
          color = "#166534";
        } else if (node.data_type !== "void") {
          fill = "#e8effa";
        }
      }
      lines.push(`  ${id} [fillcolor="${fill}", color="${color}", label="${escDot(lbl)}"];`);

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
    if (run.output && run.output.length > 0) {
      elOutput.textContent = run.output.join("\n");
    } else if (run.failed_phase !== null) {
      elOutput.textContent = "(Stopped due to error — no output)";
    } else {
      elOutput.textContent = "(Program produced no output)";
    }

    const errs = run.errors || [];
    const warns = run.warnings || [];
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

  /* ---------- Sticky Progress Bar ---------- */
  function renderProgressBar(progress) {
    elProgress.innerHTML = "";
    for (const p of progress) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `step-pill status-${esc(p.status)}`;
      btn.innerHTML = `<span class="step-name">${p.phase}. ${esc(p.name)}</span><span>${esc(statusLabel(p.status))}</span>`;
      btn.addEventListener("click", () => {
        const target = document.getElementById(`phase-${p.phase}`);
        if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      elProgress.appendChild(btn);
    }
  }

  /* ---------- Phase Card Shell ---------- */
  function makePhaseCard(phaseObj) {
    const card = document.createElement("section");
    card.id = `phase-${phaseObj.phase}`;
    card.className = "phase-card";

    const header = document.createElement("div");
    header.className = "phase-header";
    header.innerHTML = `<h2>Phase ${phaseObj.phase}: ${esc(phaseObj.name)}</h2><span class="status-badge status-${esc(phaseObj.status)}">${esc(statusLabel(phaseObj.status))}</span>`;

    const intro = document.createElement("p");
    intro.className = "phase-intro";
    intro.textContent = PHASE_INTROS[phaseObj.phase] || "";

    const body = document.createElement("div");
    body.className = "phase-body";

    card.append(header, intro, body);
    return { card, body };
  }

  function renderInlineErrors(errors) {
    if (!errors || errors.length === 0) return "";
    return errors
      .map((e) => {
        let extra = "";
        if (e.hint) {
          extra = `<div style="margin-top:6px;"><strong>Hint:</strong> ${esc(e.hint.message)}</div><pre>${esc(e.hint.source_line)}\n${esc(e.hint.pointer)}</pre>`;
        }
        return `<div class="inline-error-box"><strong>Line ${esc(e.line)}, Col ${esc(e.column)}:</strong> ${esc(e.message)}<pre>${esc(e.source_line)}\n${esc(e.pointer)}</pre>${extra}</div>`;
      })
      .join("");
  }

  /* ---------- Phase 1: Lexical ---------- */
  function tokenClass(tokenType) {
    if (keywordSet.has(tokenType)) return "Keyword";
    if (tokenType === "id") return "Identifier";
    if (["int", "float", "string", "sach", "jhoot", "badnum"].includes(tokenType)) return "Literal";
    if (["=", "+", "-", "*", "/", "%", "==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"].includes(tokenType)) return "Operator";
    if (["(", ")", "{", "}", ";"].includes(tokenType)) return "Delimiter";
    return "Literal";
  }

  function renderPhase1(p) {
    const { card, body } = makePhaseCard(p);
    if (p.errors && p.errors.length) {
      body.insertAdjacentHTML("beforeend", renderInlineErrors(p.errors));
    }

    const rt = p.regex_tree;
    const dfa = p.lexer_dfa;

    // Token REs + Keywords
    const reRows = rt.token_res.map((r) => ({
      Priority: r.priority,
      Rule: r.token_kind,
      Category: r.category,
      "Regular Expression": r.display_regex,
    }));
    const kwChips = p.keywords.map((k) => `<span class="kw-chip">${esc(k)}</span>`).join("");
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Token Regular Expressions (over 23 disjoint character classes)</h3>${renderTable(
        ["Priority", "Rule", "Category", "Regular Expression"],
        reRows,
        { compact: true, monoCols: new Set(["Rule", "Regular Expression"]) }
      )}</div>`
    );
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Keyword Lookup Table (scanned as <code>id</code>, then resolved)</h3><div class="keyword-chips">${kwChips}</div></div>`
    );

    // Followpos table
    const fpRows = rt.followpos_table.map((r) => ({
      Position: r.position,
      Symbol: r.symbol,
      Rule: r.rule,
      Followpos: `{${r.followpos.join(", ")}}`,
    }));
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Followpos Table (${fpRows.length} positions)</h3>${renderTable(
        ["Position", "Symbol", "Rule", "Followpos"],
        fpRows,
        { compact: true, scrollInside: true, monoCols: new Set(["Symbol", "Rule", "Followpos"]) }
      )}</div>`
    );

    // Lexer DFA Diagram
    const dfaSection = document.createElement("div");
    dfaSection.className = "section-block";
    dfaSection.innerHTML = `<h3>Lexer DFA (${dfa.state_count} states, start = S${dfa.start_state})</h3>`;
    dfaSection.appendChild(
      createDiagramBox("Lexer DFA", buildLexerDfaDot(dfa), {
        searchPlaceholder: "Search state or token (e.g. S21, badnum)…",
        height: 360,
      })
    );
    body.appendChild(dfaSection);

    // Transition Table
    const tCols = ["State", "Accepting", ...dfa.char_classes];
    const tRows = dfa.states.map((st) => {
      const row = {
        State: `S${st.state}`,
        Accepting: st.is_accepting ? `${st.accepts} (${st.category})` : "—",
      };
      for (const cls of dfa.char_classes) {
        const dst = st.transitions[cls];
        row[cls] = dst !== undefined ? `S${dst}` : "";
      }
      return row;
    });
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>DFA Transition Table</h3>${renderTable(tCols, tRows, {
        compact: true,
        scrollInside: true,
        monoCols: new Set(["State", ...dfa.char_classes]),
      })}</div>`
    );

    // Tokens scanned from current program
    const tokRows = p.tokens.map((t) => ({
      "Line:Col": `L${t.line}:C${t.column}`,
      Class: tokenClass(t.token_type),
      "Token Type": t.token_type,
      Lexeme: t.lexeme,
      Value: t.value === null ? "—" : String(t.value),
      "Accepting State": t.accepting_state !== null ? `S${t.accepting_state}` : "—",
    }));
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Tokens (${tokRows.length})</h3>${renderTable(
        ["Line:Col", "Class", "Token Type", "Lexeme", "Value", "Accepting State"],
        tokRows,
        { emptyText: "No tokens scanned.", compact: true, monoCols: new Set(["Line:Col", "Class", "Token Type", "Lexeme", "Value", "Accepting State"]) }
      )}</div>`
    );

    // Phase 1 Symbol Table
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Symbol Table Snapshot (Phase 1)</h3>${renderSymbolTable(p.symbol_table)}</div>`
    );

    return card;
  }

  /* ---------- Phase 2: Grammar ---------- */
  function renderGrammarGroupedText(g) {
    return g.grouped.map((row) => row.display).join("\n");
  }

  function renderPhase2(p) {
    const { card, body } = makePhaseCard(p);
    const g = p.grammar;
    const ll1d = p.ll1_display;

    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Original Grammar (${g.production_count} productions, ${g.non_terminal_count} non-terminals, ${g.terminal_count} terminals)</h3><div class="grammar-box"><pre class="grammar-pre">${esc(renderGrammarGroupedText(g))}</pre></div></div>`
    );

    const ft = ll1d.final_ll1_table;
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block">
        <h3>LL(1) Three-Step Display Transformation (display only)</h3>
        <div class="notice-box">${esc(ll1d.display_only_note)} Final left-factored table status: <strong>${ft.is_conflict_free ? "Conflict-free (0 conflicts)" : `${ft.conflict_count} conflict(s)`}</strong>.</div>
        <div class="grammar-grid" style="margin-top:8px;">
          <div class="grammar-box"><h4>Step 1: Original Grammar</h4><pre class="grammar-pre">${esc(renderGrammarGroupedText(ll1d.step_1_original))}</pre></div>
          <div class="grammar-box"><h4>Step 2: Left Recursion Removed (${ll1d.step_2_left_recursion_removed.non_terminal_count} NTs)</h4><pre class="grammar-pre">${esc(renderGrammarGroupedText(ll1d.step_2_left_recursion_removed))}</pre></div>
          <div class="grammar-box"><h4>Step 3: Left Factored (${ll1d.step_3_left_factored.non_terminal_count} NTs)</h4><pre class="grammar-pre">${esc(renderGrammarGroupedText(ll1d.step_3_left_factored))}</pre></div>
        </div>
      </div>`
    );

    // Final LL(1) display table (non-empty cells per row)
    const ll1Cols = ["Non-Terminal", ...ft.terminals];
    const ll1Rows = ft.non_terminals.map((nt) => {
      const row = { "Non-Terminal": nt };
      for (const t of ft.terminals) {
        const entries = (ft.table[nt] && ft.table[nt][t]) || [];
        row[t] = entries.join(" | ");
      }
      return row;
    });
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Step 3 LL(1) Parsing Table (display only)</h3>${renderTable(ll1Cols, ll1Rows, {
        compact: true,
        monoCols: new Set(ll1Cols),
      })}</div>`
    );

    // FIRST and FOLLOW
    const ffRows = p.first_follow.table.map((r) => ({
      "Non-Terminal": r.non_terminal,
      "FIRST ( )": `{ ${r.first.join(", ")} }`,
      "FOLLOW ( )": `{ ${r.follow.join(", ")} }`,
    }));
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>FIRST &amp; FOLLOW Sets</h3>${renderTable(
        ["Non-Terminal", "FIRST ( )", "FOLLOW ( )"],
        ffRows,
        { monoCols: new Set(["Non-Terminal", "FIRST ( )", "FOLLOW ( )"]) }
      )}</div>`
    );

    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Symbol Table Snapshot (Phase 2)</h3>${renderSymbolTable(p.symbol_table)}</div>`
    );
    return card;
  }

  /* ---------- Phase 3: Parser ---------- */
  function renderLrSection(container, p, p4) {
    container.innerHTML = "";
    const parserNames = ["SLR(1)", "LALR(1)", "CLR(1)", "LR(0)"];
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

    const selectEl = document.createElement("select");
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
    heading.textContent = `${selectedLrParser} Automaton (${auto.state_count} states)`;
    container.appendChild(heading);

    if (auto.state_count > 150) {
      const topBar = document.createElement("div");
      topBar.className = "search-bar-row";
      topBar.appendChild(selectEl);
      const searchIn = document.createElement("input");
      searchIn.type = "text";
      searchIn.placeholder = "Search state, item, or symbol…";
      topBar.appendChild(searchIn);
      const note = document.createElement("span");
      note.className = "muted-note";
      note.textContent = `Showing searchable state table because ${auto.state_count} states > 150.`;
      topBar.appendChild(note);
      container.appendChild(topBar);

      const tableHost = document.createElement("div");
      container.appendChild(tableHost);

      function renderSearchableStates() {
        const q = searchIn.value.trim().toLowerCase();
        const filtered = auto.states
          .filter((st) => {
            if (!q) return true;
            if (st.label.toLowerCase().includes(q)) return true;
            return st.items.some((it) => it.toLowerCase().includes(q));
          })
          .map((st) => ({
            State: st.label,
            Items: st.items.join(" | "),
            Transitions: Object.entries(st.transitions)
              .map(([sym, dst]) => `${sym} → ${dst}`)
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
    const effectiveVisitedOnly = canFilterVisited && lrVisitedOnly;

    const btnToggle = document.createElement("button");
    btnToggle.type = "button";
    if (canFilterVisited) {
      btnToggle.textContent = effectiveVisitedOnly
        ? `Show all ${auto.state_count} states`
        : `Visited states only (${visitedSet.size})`;
      btnToggle.className = effectiveVisitedOnly ? "btn-active" : "";
      btnToggle.addEventListener("click", () => {
        lrVisitedOnly = !lrVisitedOnly;
        renderLrSection(container, p, p4);
      });
    } else {
      btnToggle.textContent = `Showing all ${auto.state_count} states`;
      btnToggle.disabled = true;
    }

    const inspector = document.createElement("div");
    inspector.className = "state-inspector";
    const stateMap = new Map(auto.states.map((s) => [s.label, s]));

    function showInspector(label) {
      const st = stateMap.get(label);
      if (!st) return;
      selectedLrStateLabel = label;
      const transText = Object.entries(st.transitions)
        .map(([k, v]) => `${k} → ${v}`)
        .join(", ");
      const flags = [];
      if (visitedSet.has(label)) flags.push("visited");
      if (errorState === label) flags.push("error state");
      inspector.textContent =
        `${label}${flags.length ? ` (${flags.join(", ")})` : ""}\n` +
        st.items.map((it) => `  ${it}`).join("\n") +
        (transText ? `\nTransitions: ${transText}` : "");
    }

    if (selectedLrStateLabel && stateMap.has(selectedLrStateLabel)) {
      showInspector(selectedLrStateLabel);
    } else {
      inspector.textContent = "Click any state node above to inspect its LR items.";
    }

    const dot = buildLrDfaDot(auto, visitedSet, errorState, effectiveVisitedOnly);
    const box = createDiagramBox(`${selectedLrParser} LR DFA`, dot, {
      searchPlaceholder: "Search state (e.g. I47)…",
      extraControls: [selectEl, btnToggle],
      inspectorEl: inspector,
      onNodeClick: showInspector,
      height: 390,
    });
    container.appendChild(box);
  }

  function renderPhase3(p, p4) {
    const { card, body } = makePhaseCard(p);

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

    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Five-Parser Comparison (Original Grammar)</h3>${renderTable(
        ["Parser", "States", "Table Size", "Build Time (ms)", "Parse Steps", "Conflicts", "Status", "Reason"],
        compRows,
        { monoCols: new Set(["States", "Table Size", "Build Time (ms)", "Parse Steps", "Conflicts"]) }
      )}</div>`
    );

    body.insertAdjacentHTML(
      "beforeend",
      `<div class="winner-banner"><strong>Winner: ${esc(p.winner)}</strong> — ${esc(p.selection_reason)}</div>`
    );

    const lrHost = document.createElement("div");
    lrHost.className = "section-block";
    body.appendChild(lrHost);
    renderLrSection(lrHost, p, p4);

    // Winner ACTION / GOTO table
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
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>${esc(p.winner)} ACTION / GOTO Table (${winTbl.states} states)</h3>${renderTable(agCols, agRows, {
        compact: true,
        scrollInside: true,
        monoCols: new Set(agCols),
      })}</div>`
    );

    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Symbol Table Snapshot (Phase 3)</h3>${renderSymbolTable(p.symbol_table)}</div>`
    );
    return card;
  }

  /* ---------- Phase 4: Syntax ---------- */
  function renderPhase4(p) {
    const { card, body } = makePhaseCard(p);
    if (p.status === "not_reached") {
      body.innerHTML = `<div class="notice-box">Not reached — fix earlier errors first.</div>`;
      return card;
    }

    if (p.errors && p.errors.length) {
      body.insertAdjacentHTML("beforeend", renderInlineErrors(p.errors));
    }

    const stepRows = p.steps.map((s) => ({
      Step: s.step,
      Stack: s.stack,
      "Remaining Input": s.input,
      Action: s.action,
    }));
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Shift-Reduce Trace (${esc(p.parser_used)}, ${stepRows.length} steps)</h3>${renderTable(
        ["Step", "Stack", "Remaining Input", "Action"],
        stepRows,
        { compact: true, scrollInside: true, monoCols: new Set(["Stack", "Remaining Input", "Action"]) }
      )}</div>`
    );

    if (p.parse_tree) {
      const ptSec = document.createElement("div");
      ptSec.className = "section-block";
      ptSec.innerHTML = `<h3>Parse Tree</h3>`;
      ptSec.appendChild(
        createDiagramBox("Parse Tree", buildParseTreeDot(p.parse_tree), {
          searchPlaceholder: "Search node…",
          height: 360,
        })
      );
      body.appendChild(ptSec);
    }

    if (p.ast) {
      const astSec = document.createElement("div");
      astSec.className = "section-block";
      astSec.innerHTML = `<h3>Abstract Syntax Tree (AST)</h3>`;
      astSec.appendChild(
        createDiagramBox("AST", buildAstDot(p.ast, false), {
          searchPlaceholder: "Search node…",
          height: 340,
        })
      );
      body.appendChild(astSec);
    }

    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Symbol Table Snapshot (Phase 4)</h3>${renderSymbolTable(p.symbol_table)}</div>`
    );
    return card;
  }

  /* ---------- Phase 5: Semantic ---------- */
  function renderPhase5(p) {
    const { card, body } = makePhaseCard(p);
    if (p.status === "not_reached") {
      body.innerHTML = `<div class="notice-box">Not reached — fix earlier errors first.</div>`;
      return card;
    }

    if (p.errors && p.errors.length) {
      body.insertAdjacentHTML("beforeend", renderInlineErrors(p.errors));
    }

    const chkSec = document.createElement("div");
    chkSec.className = "section-block";
    chkSec.innerHTML = `<h3>Semantic Checklist</h3>`;
    for (const grp of p.checklist) {
      const det = document.createElement("details");
      det.className = "checklist-group";
      det.open = true;
      const summary = document.createElement("summary");
      summary.innerHTML =
        `<span>${esc(grp.category)}</span>` +
        `<span class="checklist-counts">` +
        `<span>pass: ${grp.passed}, fail: ${grp.failed}, warn: ${grp.warnings}</span>` +
        `<span class="status-badge status-${esc(grp.status)}">${esc(statusLabel(grp.status))}</span>` +
        `</span>`;
      det.appendChild(summary);
      const ul = document.createElement("ul");
      ul.className = "checklist-items";
      if (grp.checks.length === 0) {
        ul.innerHTML = `<li class="muted-note">No checks required for this program.</li>`;
      } else {
        for (const c of grp.checks) {
          const li = document.createElement("li");
          li.innerHTML =
            `<span class="status-badge status-${esc(c.result)}">${esc(statusLabel(c.result))}</span>` +
            `<span class="mono">L${esc(c.line)}</span>` +
            `<span>${esc(c.message)}</span>`;
          ul.appendChild(li);
        }
      }
      det.appendChild(ul);
      chkSec.appendChild(det);
    }
    body.appendChild(chkSec);

    if (p.annotated_ast) {
      const astSec = document.createElement("div");
      astSec.className = "section-block";
      astSec.innerHTML = `<h3>Annotated AST (with types &amp; scopes)</h3>`;
      astSec.appendChild(
        createDiagramBox("Annotated AST", buildAstDot(p.annotated_ast, true), {
          searchPlaceholder: "Search node or type…",
          height: 360,
        })
      );
      body.appendChild(astSec);
    }

    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Symbol Table Snapshot (Phase 5)</h3>${renderSymbolTable(p.symbol_table)}</div>`
    );
    return card;
  }

  /* ---------- Phase 6: Execution ---------- */
  function renderPhase6(p) {
    const { card, body } = makePhaseCard(p);
    if (p.status === "not_reached") {
      body.innerHTML = `<div class="notice-box">Not reached — fix earlier errors first.</div>`;
      return card;
    }

    if (p.errors && p.errors.length) {
      body.insertAdjacentHTML("beforeend", renderInlineErrors(p.errors));
    }

    const outText =
      p.output && p.output.length > 0 ? p.output.join("\n") : "(No output printed)";
    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Program Output (loop iterations: ${esc(p.loop_iterations)})</h3><pre class="output-box">${esc(outText)}</pre></div>`
    );

    body.insertAdjacentHTML(
      "beforeend",
      `<div class="section-block"><h3>Symbol Table Snapshot (Phase 6 — Final)</h3>${renderSymbolTable(p.symbol_table)}</div>`
    );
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

      renderLeftOutputAndDiagnostics(run);
      renderProgressBar(run.progress);

      const [p1, p2, p3, p4, p5, p6] = run.phases;
      elPhases.innerHTML = "";
      elPhases.append(
        renderPhase1(p1),
        renderPhase2(p2),
        renderPhase3(p3, p4),
        renderPhase4(p4),
        renderPhase5(p5),
        renderPhase6(p6)
      );
    } catch (err) {
      elPhases.innerHTML = `<div class="inline-error-box">Failed to run compiler: ${esc(err.message)}</div>`;
    } finally {
      elRunBtn.disabled = false;
    }
  }

  async function loadExample(name) {
    const resp = await fetch(`/api/examples/${encodeURIComponent(name)}`);
    if (!resp.ok) return;
    const data = await resp.json();
    elEditor.value = data.code;
    syncEditor();
    await runCode();
  }

  async function init() {
    elEditor.addEventListener("input", syncEditor);
    elEditor.addEventListener("scroll", syncEditor);
    elEditor.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        runCode();
      }
    });
    elRunBtn.addEventListener("click", runCode);
    elExample.addEventListener("change", () => loadExample(elExample.value));

    try {
      const [staticResp, exResp] = await Promise.all([
        fetch("/api/static"),
        fetch("/api/examples"),
      ]);
      staticData = await staticResp.json();
      keywordSet = new Set(staticData.keywords || []);
      const exData = await exResp.json();
      elExample.innerHTML = "";
      for (const item of exData.examples) {
        const opt = document.createElement("option");
        opt.value = item.name;
        opt.textContent = item.label;
        if (item.name === exData.default) opt.selected = true;
        elExample.appendChild(opt);
      }
      if (exData.default) {
        await loadExample(exData.default);
      } else {
        syncEditor();
      }
    } catch (err) {
      elPhases.innerHTML = `<div class="inline-error-box">Startup error: ${esc(err.message)}</div>`;
    }
  }

  init();
})();
