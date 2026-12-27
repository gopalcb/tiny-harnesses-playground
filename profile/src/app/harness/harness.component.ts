import { AfterViewInit, Component, DestroyRef, ViewEncapsulation, inject } from "@angular/core";
import { mountHarness } from "../../../../canvas-agent/ui/main";

@Component({
  host: { id: "tiny-harness", "data-api-prefix": "/canvas-agent" },
  templateUrl: "../../../../canvas-agent/ui/harness.html",
  styleUrl: "../../../../canvas-agent/ui/style.css",
  // Shared with the standalone page. All rules are scoped under #tiny-harness
  // so they also cover the transcript and controls created at runtime.
  encapsulation: ViewEncapsulation.None,
})
export class HarnessComponent implements AfterViewInit {
  private readonly destroyRef = inject(DestroyRef);

  ngAfterViewInit() {
    this.destroyRef.onDestroy(mountHarness());
  }
}
