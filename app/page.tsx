"use client";

import { useRef, useState } from "react";

type Frame = { url: string; label: string };

const FRAMES_TO_EXTRACT = 8;
const FRAME_LABELS = [
  "Setup",
  "Load",
  "Stride",
  "Foot plant",
  "Launch",
  "Contact",
  "Extension",
  "Finish",
];

async function extractFramesFromVideo(file: File): Promise<Frame[]> {
  return new Promise((resolve, reject) => {
    const video = document.createElement("video");
    video.preload = "auto";
    video.muted = true;
    video.playsInline = true;
    video.src = URL.createObjectURL(file);

    video.addEventListener("error", () => reject(new Error("Could not read video file")));
    video.addEventListener("loadedmetadata", async () => {
      try {
        const duration = video.duration;
        if (!Number.isFinite(duration) || duration <= 0) {
          reject(new Error("Video has no playable duration"));
          return;
        }
        const canvas = document.createElement("canvas");
        canvas.width = Math.min(video.videoWidth, 960);
        canvas.height = Math.round(canvas.width * (video.videoHeight / video.videoWidth));
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          reject(new Error("Canvas not supported"));
          return;
        }

        const frames: Frame[] = [];
        for (let i = 0; i < FRAMES_TO_EXTRACT; i++) {
          const t = (duration * (i + 0.5)) / FRAMES_TO_EXTRACT;
          await seekTo(video, t);
          ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
          frames.push({
            url: canvas.toDataURL("image/jpeg", 0.82),
            label: FRAME_LABELS[i] ?? `Frame ${i + 1}`,
          });
        }
        URL.revokeObjectURL(video.src);
        resolve(frames);
      } catch (e) {
        reject(e);
      }
    });
  });
}

function seekTo(video: HTMLVideoElement, time: number): Promise<void> {
  return new Promise((resolve) => {
    const onSeeked = () => {
      video.removeEventListener("seeked", onSeeked);
      resolve();
    };
    video.addEventListener("seeked", onSeeked);
    video.currentTime = time;
  });
}

async function loadImageAsFrame(file: File, label: string): Promise<Frame> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = (e) => {
      const src = e.target?.result;
      if (typeof src !== "string") {
        reject(new Error("Could not read image"));
        return;
      }
      const img = new Image();
      img.onload = () => {
        const canvas = document.createElement("canvas");
        const maxW = 960;
        const scale = Math.min(1, maxW / img.width);
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          reject(new Error("Canvas not supported"));
          return;
        }
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        resolve({ url: canvas.toDataURL("image/jpeg", 0.85), label });
      };
      img.onerror = () => reject(new Error("Image could not be decoded"));
      img.src = src;
    };
    reader.onerror = () => reject(new Error("File could not be read"));
    reader.readAsDataURL(file);
  });
}

function renderAnalysis(text: string): string {
  const escaped = text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  return escaped
    .replace(/^## (.+)$/gm, "<h2>$1</h2>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*\n]+)\*/g, "<em>$1</em>")
    .replace(/^- (.+)$/gm, "<li>$1</li>")
    .replace(/^(\d+)\. (.+)$/gm, "<li>$2</li>")
    .replace(/(<li>.*<\/li>\n?)+/g, (m) => `<ul>${m}</ul>`);
}

export default function Page() {
  const [frames, setFrames] = useState<Frame[]>([]);
  const [notes, setNotes] = useState("");
  const [status, setStatus] = useState<string>("");
  const [analysis, setAnalysis] = useState<string>("");
  const [analyzing, setAnalyzing] = useState(false);
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  async function handleFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setStatus("");
    setAnalysis("");

    const videos = Array.from(files).filter((f) => f.type.startsWith("video/"));
    const images = Array.from(files).filter((f) => f.type.startsWith("image/"));

    try {
      if (videos.length > 0) {
        setStatus("Extracting frames from video...");
        const newFrames = await extractFramesFromVideo(videos[0]);
        setFrames(newFrames);
        setStatus(`Extracted ${newFrames.length} frames. Ready to analyze.`);
      } else if (images.length > 0) {
        setStatus("Loading photos...");
        const newFrames: Frame[] = [];
        for (let i = 0; i < images.length && i < 12; i++) {
          newFrames.push(await loadImageAsFrame(images[i], `Photo ${i + 1}`));
        }
        setFrames(newFrames);
        setStatus(`Loaded ${newFrames.length} photos. Ready to analyze.`);
      } else {
        setStatus("Please upload a video or one or more images.");
      }
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      setStatus(`Error: ${message}`);
    }
  }

  function removeFrame(index: number) {
    setFrames((f) => f.filter((_, i) => i !== index));
  }

  function reset() {
    setFrames([]);
    setNotes("");
    setAnalysis("");
    setStatus("");
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  async function analyze() {
    if (frames.length === 0) return;
    setAnalyzing(true);
    setAnalysis("");
    setStatus("Sending to coach...");

    try {
      const resp = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          frames: frames.map((f) => f.url),
          notes: notes.trim() || undefined,
        }),
      });

      if (!resp.ok || !resp.body) {
        const errText = await resp.text();
        setStatus(`Error: ${errText || resp.statusText}`);
        setAnalyzing(false);
        return;
      }

      setStatus("Coach is analyzing your swing...");
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let accumulated = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        accumulated += decoder.decode(value, { stream: true });
        setAnalysis(accumulated);
      }
      setStatus("");
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      setStatus(`Error: ${message}`);
    } finally {
      setAnalyzing(false);
    }
  }

  return (
    <div className="container">
      <header>
        <h1>Dean's Swing Coach</h1>
        <p className="tagline">
          Upload a swing. Get coached. Modeled on <strong>Alex Bregman</strong>.
        </p>
      </header>

      <div
        className={`dropzone ${dragging ? "dragging" : ""}`}
        onClick={() => fileInputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
      >
        <p className="primary">Drop a swing video or photos here, or tap to choose</p>
        <p>Side-angle video works best. Slow-mo is great. You can also pick a few stills.</p>
        <input
          ref={fileInputRef}
          type="file"
          accept="video/*,image/*"
          multiple
          onChange={(e) => handleFiles(e.target.files)}
        />
      </div>

      {status && <p className="status" style={{ marginTop: 12 }}>{status}</p>}

      {frames.length > 0 && (
        <div className="card" style={{ marginTop: 20 }}>
          <div className="frames">
            {frames.map((frame, i) => (
              <div key={i} className="frame">
                <img src={frame.url} alt={frame.label} />
                <span className="label">{frame.label}</span>
                <button
                  className="remove"
                  onClick={() => removeFrame(i)}
                  aria-label="Remove frame"
                  title="Remove"
                >
                  ×
                </button>
              </div>
            ))}
          </div>

          <textarea
            className="notes"
            placeholder="Optional: anything you want the coach to focus on? (e.g. 'I feel like I'm rolling over the ball')"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            style={{ marginTop: 16 }}
          />

          <div className="actions">
            <button className="primary" onClick={analyze} disabled={analyzing}>
              {analyzing ? "Analyzing..." : "Analyze my swing"}
            </button>
            <button className="secondary" onClick={reset} disabled={analyzing}>
              Reset
            </button>
          </div>
        </div>
      )}

      {analysis && (
        <div
          className="analysis"
          dangerouslySetInnerHTML={{
            __html:
              renderAnalysis(analysis) +
              (analyzing ? '<span class="thinking-cursor"></span>' : ""),
          }}
        />
      )}

      <footer>Built for Dean. Coach respectfully. Keep swinging.</footer>
    </div>
  );
}
