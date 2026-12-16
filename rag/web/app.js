"use strict";

const $ = (id) => document.getElementById(id);
const estadoApp = { sesion: null, ocupado: false, historial: [], info: null };

// Enlaces de las respuestas: siempre en pestaña nueva y sin opener.
function configurarSaneado() {
  DOMPurify.addHook("afterSanitizeAttributes", (nodo) => {
    if (nodo.tagName === "A") {
      nodo.setAttribute("target", "_blank");
      nodo.setAttribute("rel", "noopener noreferrer");
    }
  });
}

// Mermaid con la paleta de la Norma v005. securityLevel "strict": sin HTML ni clics en las etiquetas.
function configurarMermaid() {
  mermaid.initialize({
    startOnLoad: false,
    securityLevel: "strict",
    theme: "base",
    fontFamily: '"Source Sans 3", system-ui, sans-serif',
    htmlLabels: false,                       // etiquetas en texto SVG, no HTML: más simple de sanear
    flowchart: { htmlLabels: false },
    themeVariables: {
      background: "#FFF8EE", primaryColor: "#F4EADC", primaryBorderColor: "#627D12",
      primaryTextColor: "#111827", secondaryColor: "#EEF0E2", tertiaryColor: "#FFF8EE",
      lineColor: "#4A5F0D", textColor: "#111827", noteBkgColor: "#DFCF65", noteTextColor: "#111827",
      actorBkg: "#F4EADC", actorBorder: "#627D12", signalColor: "#4A5F0D", fontSize: "15px",
    },
  });
}

let contadorDiagramas = 0;

// En sequenceDiagram, Mermaid muestra las comillas literalmente: se quitan las que envuelven
// nombres de participantes, mensajes y rótulos de bloques (loop, alt, opt, note...).
function normalizarMermaid(fuente) {
  if (!/^\s*sequenceDiagram/.test(fuente)) return fuente;
  return fuente.split("\n").map((l) => l
    .replace(/(\bas\s+)"([^"]*)"\s*$/, "$1$2")
    .replace(/(:\s*)"([^"]*)"\s*$/, "$1$2")
    .replace(/^(\s*(?:loop|alt|else|opt|par|and|critical|break|rect)\s+)"([^"]*)"\s*$/, "$1$2"))
    .join("\n");
}

// Reemplaza cada bloque ```mermaid por su diagrama. Si la sintaxis falla, deja el código y avisa.
async function dibujarDiagramas(contenedor) {
  for (const code of contenedor.querySelectorAll("pre > code.language-mermaid")) {
    const pre = code.parentElement;
    const fuente = normalizarMermaid(code.textContent);
    const figura = nodo("figure", "diagrama");
    try {
      const { svg } = await mermaid.render(`diagrama-${++contadorDiagramas}`, fuente);
      figura.innerHTML = DOMPurify.sanitize(svg, { USE_PROFILES: { svg: true, svgFilters: true, html: true },
        ADD_TAGS: ["foreignObject", "style"] });
      const det = nodo("details", "diagrama-codigo");
      det.append(nodo("summary", "", "Ver código Mermaid"), pre.cloneNode(true));
      const bajar = nodo("button", "secundario", "Descargar SVG");
      bajar.type = "button";
      bajar.addEventListener("click", () => {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
        a.download = `diagrama-${contadorDiagramas}.svg`;
        a.click();
        URL.revokeObjectURL(a.href);
      });
      const pie = nodo("figcaption");
      pie.append(det, bajar);
      figura.append(pie);
      pre.replaceWith(figura);
    } catch (e) {
      document.getElementById(`ddiagrama-${contadorDiagramas}`)?.remove();   // restos que deja Mermaid al fallar
      pre.after(nodo("p", "error", `No se pudo dibujar el diagrama: ${String(e.message || e).split("\n")[0]}`));
    }
  }
}

function markdownSeguro(texto) {
  return DOMPurify.sanitize(marked.parse(texto, { gfm: true, breaks: false }),
    { USE_PROFILES: { html: true }, FORBID_TAGS: ["style", "form", "input", "img"] });
}

async function cargarEstado() {
  try {
    const r = await fetch("/api/estado");
    const e = await r.json();
    estadoApp.info = e;
    $("c-corrida").textContent = (e.corrida || "—").replace(/T(\d\d)-(\d\d)-\d\dZ$/, " $1:$2");
    $("c-paginas").textContent = e.paginas.toLocaleString("es-CL") +
      (e.adicionales ? ` + ${e.adicionales} ${e.adicionales === 1 ? "artículo" : "artículos"}` : "");
    $("c-trozos").textContent = e.trozos.toLocaleString("es-CL");
    $("c-modelo").textContent = `Sonnet 5.5 · esfuerzo ${e.esfuerzo === "medium" ? "medio" : e.esfuerzo}`;
  } catch {
    $("c-corrida").textContent = "sin índice";
  }
}

function nodo(tag, clase, texto) {
  const n = document.createElement(tag);
  if (clase) n.className = clase;
  if (texto !== undefined) n.textContent = texto;
  return n;
}

function describirHerramienta(ev) {
  if (ev.nombre === "buscar") return `Buscó: “${ev.entrada.consulta ?? ""}”`;
  if (ev.nombre === "leer_pagina") return `Leyó: ${ev.entrada.ruta ?? ""}${ev.entrada.parte > 1 ? ` (parte ${ev.entrada.parte})` : ""}`;
  return ev.nombre;
}

function bajarAlFinal() { const m = $("mensajes"); m.scrollTop = m.scrollHeight; }

async function preguntar(pregunta) {
  if (estadoApp.ocupado || !pregunta.trim()) return;
  estadoApp.ocupado = true;
  $("b-enviar").disabled = true;
  $("vacio")?.remove();

  const lista = $("mensajes");
  lista.append(nodo("div", "msg msg-usuario", pregunta));
  const caja = nodo("div", "msg msg-asistente");
  const actividad = nodo("div", "actividad");
  const respuesta = nodo("div", "respuesta escribiendo");
  caja.append(actividad, respuesta);
  lista.append(caja);
  bajarAlFinal();

  const turno = { pregunta, respuesta: "", acciones: [], fuentes: [] };
  let pendiente = false;
  let terminado = false;            // tras el render final, un cuadro pendiente no debe borrar los diagramas
  const pintar = () => {
    if (pendiente || terminado) return;
    pendiente = true;
    requestAnimationFrame(() => {
      pendiente = false;
      if (terminado) return;
      respuesta.innerHTML = markdownSeguro(turno.respuesta);
      bajarAlFinal();
    });
  };

  const manejar = (ev) => {
    switch (ev.tipo) {
      case "sesion": estadoApp.sesion = ev.id; break;
      case "turno": if (turno.respuesta && !turno.respuesta.endsWith("\n\n")) turno.respuesta += "\n\n"; break;
      case "texto": turno.respuesta += ev.delta; pintar(); break;
      case "herramienta": {
        const t = describirHerramienta(ev);
        turno.acciones.push(t);
        actividad.append(nodo("span", "", t));
        bajarAlFinal();
        break;
      }
      case "fuentes": turno.fuentes = ev.lista; break;
      case "error": caja.append(nodo("p", "error", `Error: ${ev.texto}`)); break;
      case "fin": {
        turno.fin = ev;
        const t = ev.tokens || {};
        const n = (x) => (x ?? 0).toLocaleString("es-CL");
        const meta = nodo("p", "meta",
          `${ev.turnos} turnos · ${(ev.duracion_ms / 1000).toFixed(1)} s · ` +
          `${n(t.total)} tokens (entrada ${n(t.entrada)}, caché escrita ${n(t.cache_escritura)}, ` +
          `caché leída ${n(t.cache_lectura)}, salida ${n(t.salida)})` +
          (ev.costo_usd_equivalente != null ? ` · equivale a US$ ${ev.costo_usd_equivalente.toFixed(4)} en API` : "") +
          (ev.error ? " · terminó con error" : ""));
        meta.title = "Con login de suscripción no se cobra por token: consume cupo. El monto es lo que costaría con API key.";
        caja.append(meta);
        estadoApp.total = (estadoApp.total || 0) + (t.total || 0);
        break;
      }
    }
  };

  try {
    const r = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-RAG": "1" },
      body: JSON.stringify({ pregunta, sesion: estadoApp.sesion }),
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `HTTP ${r.status}`);
    const lector = r.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await lector.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let corte;
      while ((corte = buf.indexOf("\n\n")) !== -1) {
        const linea = buf.slice(0, corte); buf = buf.slice(corte + 2);
        if (linea.startsWith("data: ")) manejar(JSON.parse(linea.slice(6)));
      }
    }
  } catch (e) {
    caja.append(nodo("p", "error", `No se pudo completar la consulta: ${e.message}`));
  } finally {
    terminado = true;
    respuesta.classList.remove("escribiendo");
    respuesta.innerHTML = markdownSeguro(turno.respuesta);
    await dibujarDiagramas(respuesta);
    const leidas = turno.fuentes.filter((f) => f.leida);
    if (turno.fuentes.length) {
      const det = nodo("details", "fuentes");
      det.append(nodo("summary", "", `Páginas consultadas (${turno.fuentes.length}${leidas.length ? `, ${leidas.length} leídas completas` : ""})`));
      const ul = nodo("ul");
      for (const f of turno.fuentes) {
        const li = nodo("li");
        const a = nodo("a", "", f.titulo);
        a.href = f.url; a.target = "_blank"; a.rel = "noopener noreferrer";
        li.append(a, document.createTextNode(` — ${f.ruta}${f.leida ? " (leída)" : ""}`));
        ul.append(li);
      }
      det.append(ul);
      caja.insertBefore(det, caja.querySelector(".meta"));
    }
    estadoApp.historial.push(turno);
    estadoApp.ocupado = false;
    $("b-enviar").disabled = false;
    $("b-exportar").disabled = false;
    bajarAlFinal();
  }
}

function exportar() {
  const i = estadoApp.info || {};
  const partes = [
    "# Consulta a la documentación de Claude",
    "",
    `- Fecha: ${new Date().toISOString().slice(0, 16).replace("T", " ")}`,
    `- Corrida del corpus (UTC): ${i.corrida ?? "—"} (${i.paginas ?? "?"} páginas)`,
    `- Modelo: ${i.modelo ?? "?"} · esfuerzo ${i.esfuerzo ?? "?"}`,
    "",
  ];
  estadoApp.historial.forEach((t, n) => {
    partes.push(`## Pregunta ${n + 1}`, "", t.pregunta, "", "### Respuesta", "", t.respuesta.trim(), "");
    if (t.fin?.tokens) {
      const k = t.fin.tokens;
      partes.push(`_${t.fin.turnos} turnos · ${(t.fin.duracion_ms / 1000).toFixed(1)} s · ${k.total} tokens ` +
        `(entrada ${k.entrada}, caché escrita ${k.cache_escritura}, caché leída ${k.cache_lectura}, salida ${k.salida})` +
        ` · equivalente API US$ ${(t.fin.costo_usd_equivalente ?? 0).toFixed(4)}_`, "");
    }
    if (t.fuentes.length) {
      partes.push("### Páginas consultadas", "");
      for (const f of t.fuentes) partes.push(`- [${f.titulo}](${f.url}) — \`${f.ruta}\`${f.leida ? " (leída)" : ""}`);
      partes.push("");
    }
  });
  const blob = new Blob([partes.join("\n")], { type: "text/markdown;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `consulta-claude-docs-${new Date().toISOString().slice(0, 10)}.md`;
  a.click();
  URL.revokeObjectURL(a.href);
}

function nuevaConversacion() {
  if (estadoApp.ocupado) return;
  estadoApp.sesion = null;
  estadoApp.historial = [];
  $("mensajes").replaceChildren(nodo("p", "vacio", "Conversación nueva. Escribe tu pregunta."));
  $("b-exportar").disabled = true;
  $("pregunta").focus();
}

document.addEventListener("DOMContentLoaded", () => {
  configurarSaneado();
  configurarMermaid();
  cargarEstado();
  $("formulario").addEventListener("submit", (e) => {
    e.preventDefault();
    const t = $("pregunta");
    const q = t.value;
    t.value = "";
    preguntar(q);
  });
  $("pregunta").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("formulario").requestSubmit(); }
  });
  for (const b of document.querySelectorAll(".ejemplo")) b.addEventListener("click", () => preguntar(b.textContent));
  $("b-exportar").addEventListener("click", exportar);
  $("b-nueva").addEventListener("click", nuevaConversacion);
});
