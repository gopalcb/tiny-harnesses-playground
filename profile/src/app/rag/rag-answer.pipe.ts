import { Pipe, PipeTransform } from "@angular/core";
import DOMPurify from "dompurify";
import { Marked } from "marked";

// Keep chat independent of the note reader's Markdown extensions. Never create
// external resources or interactive links from streamed, untrusted content.
const markdown = new Marked({
  gfm: true,
  renderer: {
    html: () => "",
    image: () => "",
    link({ tokens }) { return this.parser.parseInline(tokens); },
  },
});

@Pipe({ name: "ragAnswer" })
export class RagAnswerPipe implements PipeTransform {
  transform(text: string): string {
    return DOMPurify.sanitize(markdown.parse(text, { async: false }), {
      ALLOWED_TAGS: [
        "p", "br", "hr", "strong", "em", "del", "code", "pre", "blockquote",
        "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6",
        "table", "thead", "tbody", "tr", "th", "td",
      ],
      ALLOWED_ATTR: ["start"],
      ALLOW_DATA_ATTR: false,
      ALLOW_ARIA_ATTR: false,
    });
  }
}
