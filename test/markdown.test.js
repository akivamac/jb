const assert = require("assert");
const markdown = require("../js/markdown.js");

let html = markdown.render("This is **bold** and _italic_.");
assert(html.includes("<strong>bold</strong>"));
assert(html.includes("<em>italic</em>"));

html = markdown.render("Use `print('hello')` here.");
assert(html.includes("<code>print('hello')</code>"));

html = markdown.render("```python\nprint('hi')\n```\nAfter.");
assert(html.includes('<pre><code class="language-python">print(\'hi\')</code></pre>'));
assert(html.includes("<p>After.</p>"));

html = markdown.render("```python\nprint('partial')", {streaming: true});
assert(!html.includes("<pre"));

html = markdown.render('<script>alert("x")</script>');
assert(!html.includes("<script"));
assert(html.includes("&lt;script&gt;"));

console.log("markdown tests passed");
