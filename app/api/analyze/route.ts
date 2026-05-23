import Anthropic from "@anthropic-ai/sdk";
import { BREGMAN_SYSTEM_PROMPT } from "@/lib/bregman";

export const runtime = "nodejs";
export const maxDuration = 300;

const client = new Anthropic();

type AnalyzeBody = {
  frames: string[];
  notes?: string;
};

function parseDataUrl(dataUrl: string): { mediaType: "image/jpeg" | "image/png" | "image/webp" | "image/gif"; data: string } | null {
  const match = dataUrl.match(/^data:(image\/(jpeg|png|webp|gif));base64,(.+)$/);
  if (!match) return null;
  return { mediaType: match[1] as "image/jpeg" | "image/png" | "image/webp" | "image/gif", data: match[3] };
}

export async function POST(req: Request) {
  let body: AnalyzeBody;
  try {
    body = (await req.json()) as AnalyzeBody;
  } catch {
    return new Response("Invalid JSON body", { status: 400 });
  }

  if (!Array.isArray(body.frames) || body.frames.length === 0) {
    return new Response("Provide at least one frame", { status: 400 });
  }
  if (body.frames.length > 12) {
    return new Response("Too many frames (max 12)", { status: 400 });
  }

  const imageBlocks: Anthropic.ImageBlockParam[] = [];
  for (let i = 0; i < body.frames.length; i++) {
    const parsed = parseDataUrl(body.frames[i]);
    if (!parsed) {
      return new Response(`Frame ${i + 1} is not a valid base64 image data URL`, { status: 400 });
    }
    imageBlocks.push({
      type: "image",
      source: { type: "base64", media_type: parsed.mediaType, data: parsed.data },
    });
  }

  const labelText: Anthropic.TextBlockParam = {
    type: "text",
    text:
      body.frames.length === 1
        ? "Here is one frame of Dean's swing. Analyze what you can see and note that more frames (especially a side-view video) would give a more complete read."
        : `Here are ${body.frames.length} frames of Dean's swing, in time order from setup through follow-through. Analyze them as a sequence.` +
          (body.notes ? `\n\nDean's note: ${body.notes}` : ""),
  };

  const userContent: Anthropic.ContentBlockParam[] = [...imageBlocks, labelText];

  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    async start(controller) {
      try {
        const apiStream = client.messages.stream({
          model: "claude-opus-4-7",
          max_tokens: 4096,
          thinking: { type: "adaptive" },
          system: [
            {
              type: "text",
              text: BREGMAN_SYSTEM_PROMPT,
              cache_control: { type: "ephemeral" },
            },
          ],
          messages: [{ role: "user", content: userContent }],
        });

        for await (const event of apiStream) {
          if (
            event.type === "content_block_delta" &&
            event.delta.type === "text_delta"
          ) {
            controller.enqueue(encoder.encode(event.delta.text));
          }
        }

        const final = await apiStream.finalMessage();
        if (final.stop_reason === "refusal") {
          controller.enqueue(
            encoder.encode("\n\n_[The model declined to analyze this content.]_"),
          );
        }
        controller.close();
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        controller.enqueue(encoder.encode(`\n\n**Error:** ${message}`));
        controller.close();
      }
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}
