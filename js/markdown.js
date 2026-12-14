(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.JoeMarkdown = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function inline(value) {
    const code = [];
    let text = String(value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

    text = text.replace(/`([^`\n]+)`/g, function (_, codeText) {
      const id = code.length;
      code.push('<code>' + codeText + '</code>');
      return "\u0000CODE" + id + "\u0000";
    });
    text = text
      .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
      .replace(/__([^_\n]+)__/g, "<strong>$1</strong>")
      .replace(/\*([^*\n]+)\*/g, "<em>$1</em>")
      .replace(/_([^_\n]+)_/g, "<em>$1</em>");

    code.forEach(function (html, id) {
      text = text.split("\u0000CODE" + id + "\u0000").join(html);
    });
    return text.replace(/\r?\n/g, "<br>");
  }

  function render(markdown, options) {
    const settings = options || {};
    const streaming = !!settings.streaming;
    const source = String(markdown == null ? "" : markdown).replace(/\r\n?/g, "\n");
    const lines = source.split("\n");
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const fence = lines[i].match(/^(`{3,}|~{3,})(.*)$/);
      if (fence) {
        const marker = fence[1][0];
        const length = fence[1].length;
        const language = (fence[2] || "").trim().split(/\s+/)[0].replace(/[^A-Za-z0-9_-]/g, "");
        let j = i + 1;
        let closed = false;
        while (j < lines.length) {
          if (new RegExp("^" + marker + "{"+ length + ",}\\s*$").test(lines[j])) {
            closed = true;
            break;
          }
          j++;
        }
        if (closed) {
          const code = escapeHtml(lines.slice(i + 1, j).join("\n"));
          const className = language ? ' class="language-' + language + '"' : "";
          out.push("<pre><code" + className + ">" + code + "</code></pre>");
          i = j + 1;
          continue;
        }
        if (streaming) {
          out.push(escapeHtml(lines.slice(i + 1).join("\n")));
          break;
        }
      }

      const heading = lines[i].match(/^(#{1,6})\s+(.+)$/);
      if (heading) {
        const level = heading[1].length;
        out.push("<h" + level + ">" + inline(heading[2]) + "</h" + level + ">");
        i++;
        continue;
      }

      const bullet = lines[i].match(/^(\s*)[-*+]\s+(.+)$/);
      if (bullet) {
        const items = [];
        while (i < lines.length) {
          const item = lines[i].match(/^(\s*)[-*+]\s+(.+)$/);
          if (!item) break;
          items.push("<li>" + inline(item[2]) + "</li>");
          i++;
        }
        out.push("<ul>" + items.join("") + "</ul>");
        continue;
      }

      const ordered = lines[i].match(/^\s*\d+\.\s+(.+)$/);
      if (ordered) {
        const items = [];
        while (i < lines.length) {
          const item = lines[i].match(/^\s*\d+\.\s+(.+)$/);
          if (!item) break;
          items.push("<li>" + inline(item[1]) + "</li>");
          i++;
        }
        out.push("<ol>" + items.join("") + "</ol>");
        continue;
      }

      if (!lines[i].trim()) {
        i++;
        continue;
      }

      const paragraph = [];
      while (i < lines.length &&
             lines[i].trim() &&
             !/^(`{3,}|~{3,})/.test(lines[i]) &&
             !/^#{1,6}\s+/.test(lines[i]) &&
             !/^(\s*)[-*+]\s+/.test(lines[i]) &&
             !/^\s*\d+\.\s+/.test(lines[i])) {
        paragraph.push(inline(lines[i]));
        i++;
      }
      out.push("<p>" + paragraph.join("<br>") + "</p>");
    }
    return out.join("");
  }

  return { escapeHtml: escapeHtml, inline: inline, render: render };
});
