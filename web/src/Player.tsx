import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  ArrowUpRight,
  LoaderCircle,
  Maximize2,
  Pause,
  Play,
  RotateCcw,
  VolumeX,
} from "lucide-react";
import type { Replayer } from "@rrweb/replay";
import replayCss from "@rrweb/replay/dist/style.css?inline";
import {
  clampTime,
  clock,
  gapBounds,
  lengthMs,
  offsetMs,
  viewportAt,
} from "./events";
import type { EventData, Finding } from "./types";

export interface PlayerHandle {
  seek(time: number): void;
}
type PlayerProps = {
  data: EventData;
  viewport: { width: number; height: number };
  findings?: Finding[];
  initialTime?: number;
  compact?: boolean;
  onTime?: (time: number) => void;
};

// Replay DOM is untrusted. rrweb runs in the application and writes into a frame
// with no script, form, navigation or network privileges. Captured inline CSS,
// data images and blob resources work without contacting a recorded website.
const DOCUMENT = `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; media-src 'none'; font-src data:; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"><meta name="referrer" content="no-referrer"><style>${replayCss}html,body{margin:0;overflow:hidden;background:#fff}.replayer-wrapper>iframe{border:0;display:block}</style></head><body></body></html>`;

export const Player = forwardRef<PlayerHandle, PlayerProps>(function Player(
  { data, viewport, findings = [], initialTime = 0, compact = false, onTime },
  ref,
) {
  const frame = useRef<HTMLIFrameElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const replay = useRef<Replayer | null>(null);
  const initial = useRef(initialTime);
  const [frameReady, setFrameReady] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(clampTime(data, initialTime));
  const [speed, setSpeed] = useState(1);
  const [skipIdle, setSkipIdle] = useState(true);
  const [stageWidth, setStageWidth] = useState(0);
  const currentTime = useRef(time);
  const end = lengthMs(data);
  const offset = offsetMs(data);
  const size = useMemo(
    () => viewportAt(data.events, data.origin_ms, time, viewport),
    [data, time, viewport],
  );
  const safeWidth = Math.min(8000, Math.max(100, size.width));
  const safeHeight = Math.min(8000, Math.max(100, size.height));
  const maxHeight = compact ? 360 : 560;
  const scale = Math.min(stageWidth / safeWidth || 1, maxHeight / safeHeight);
  const stageHeight = Math.max(180, safeHeight * scale);

  useEffect(() => {
    const node = stage.current;
    if (!node) return;
    const observer = new ResizeObserver((entries) =>
      setStageWidth(entries[0]?.contentRect.width ?? 0),
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const seek = useCallback(
    (target: number) => {
      const next = clampTime(data, target);
      currentTime.current = next;
      initial.current = next;
      // At the last exact event rrweb can emit finish after the seek.
      const playerTime = Math.max(0, Math.min(next - offset, end - offset - 1));
      replay.current?.pause(playerTime);
      setTime(next);
      setPlaying(false);
      onTime?.(next);
    },
    [data, offset, end, onTime],
  );
  useImperativeHandle(ref, () => ({ seek }), [seek]);

  useEffect(() => {
    if (!frameReady) return;
    const root = frame.current?.contentDocument?.body;
    if (!root) return;
    let active = true;
    let instance: Replayer | null = null;
    setReady(false);
    setPlaying(false);
    setError("");
    if (data.events.length < 2) {
      setError("This session needs a complete snapshot before it can play.");
      return;
    }
    void import("@rrweb/replay")
      .then(({ Replayer }) => {
        if (!active) return;
        instance = new Replayer(
          data.events as ConstructorParameters<typeof Replayer>[0],
          {
            root,
            speed: 1,
            skipInactive: true,
            showWarning: false,
            mouseTail: {
              duration: 700,
              lineCap: "round",
              lineWidth: 3,
              strokeStyle: "#ed654b",
            },
            triggerFocus: false,
            UNSAFE_replayCanvas: false,
            insertStyleRules: [
              "*,*::before,*::after{animation-duration:1ms!important;animation-delay:0s!important;animation-iteration-count:1!important;transition:none!important}",
              "video,audio,iframe,object,embed{visibility:hidden!important}",
            ],
          },
        );
        replay.current = instance;
        instance.pause(
          Math.max(0, clampTime(data, initial.current) - offsetMs(data)),
        );
        instance.on("finish", () => {
          if (active) {
            setPlaying(false);
            setTime(lengthMs(data));
          }
        });
        setReady(true);
      })
      .catch((failure: unknown) => {
        if (active)
          setError(
            failure instanceof Error
              ? failure.message
              : "The recording could not be played.",
          );
      });
    return () => {
      active = false;
      instance?.destroy();
      replay.current = null;
      root.replaceChildren();
    };
  }, [data, frameReady]);

  useEffect(() => {
    replay.current?.setConfig({ speed, skipInactive: skipIdle });
  }, [speed, skipIdle, ready]);
  useEffect(() => {
    if (!playing) return;
    let animation = 0;
    const tick = () => {
      const next = Math.min(
        end,
        (replay.current?.getCurrentTime() ?? 0) + offset,
      );
      currentTime.current = next;
      initial.current = next;
      setTime(next);
      onTime?.(next);
      animation = requestAnimationFrame(tick);
    };
    animation = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(animation);
  }, [playing, end, offset, onTime]);

  const toggle = () => {
    if (!replay.current) return;
    if (playing) {
      replay.current.pause();
      setPlaying(false);
    } else {
      const start =
        currentTime.current >= end - 50 ? offset : currentTime.current;
      replay.current.play(Math.max(0, start - offset));
      setPlaying(true);
    }
  };

  return (
    <div className={`replay-player ${compact ? "compact-player" : ""}`}>
      <div className="player-topline">
        <span>
          <span className="recorded-dot" /> Recorded session
        </span>
        <span>
          {size.width} × {size.height}
          <VolumeX size={13} aria-label="No audio recorded" />
        </span>
      </div>
      <div className="player-stage" ref={stage} style={{ height: stageHeight }}>
        <iframe
          ref={frame}
          title="Sandboxed session recording"
          srcDoc={DOCUMENT}
          sandbox="allow-same-origin"
          referrerPolicy="no-referrer"
          onLoad={() => setFrameReady(true)}
          style={{
            width: safeWidth,
            height: safeHeight,
            transform: `scale(${scale})`,
            left: Math.max(0, (stageWidth - safeWidth * scale) / 2),
          }}
        />
        {!ready && !error && (
          <div className="player-loading">
            <LoaderCircle className="spin" size={22} />
            <span>Opening the recording</span>
          </div>
        )}
        {error && (
          <div className="player-loading" role="alert">
            <span>{error}</span>
          </div>
        )}
      </div>
      <div className="player-controls">
        <div className="scrubber">
          <div className="scrubber-track">
            <div
              className="scrubber-progress"
              style={{ width: `${end ? (time / end) * 100 : 0}%` }}
            />
            {data.gaps.map((gap, i) => {
              const [start, finish] = gapBounds(gap);
              return (
                <span
                  key={i}
                  className="scrubber-gap"
                  title="Missing recording data"
                  style={{
                    left: `${(start / end) * 100}%`,
                    width: `${((finish - start) / end) * 100}%`,
                  }}
                />
              );
            })}
          </div>
          <input
            type="range"
            min={offset}
            max={Math.max(offset + 1, end)}
            step={1}
            value={time}
            onChange={(event) => seek(Number(event.target.value))}
            onKeyDown={(event) => {
              if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
                event.preventDefault();
                seek(time + (event.key === "ArrowRight" ? 1000 : -1000));
              }
            }}
            aria-label="Position in recording"
            aria-valuetext={clock(time)}
            disabled={!ready}
          />
          {findings.map((finding) => (
            <button
              key={finding.id}
              className="scrubber-marker"
              style={{
                left: `${Math.min(98, (finding.t_start_ms / end) * 100)}%`,
              }}
              title={`${clock(finding.t_start_ms)}: ${finding.title}`}
              aria-label={`Jump to ${finding.title} at ${clock(finding.t_start_ms)}`}
              onClick={() => seek(finding.t_start_ms)}
            />
          ))}
        </div>
        <div className="transport">
          <div>
            <button
              className="icon-button play-toggle"
              aria-label={playing ? "Pause recording" : "Play recording"}
              onClick={toggle}
              disabled={!ready}
            >
              {playing ? (
                <Pause size={17} fill="currentColor" />
              ) : (
                <Play size={17} fill="currentColor" />
              )}
            </button>
            <button
              className="icon-button"
              aria-label="Restart recording"
              onClick={() => seek(0)}
              disabled={!ready}
            >
              <RotateCcw size={15} />
            </button>
            <span className="player-clock">
              {clock(time)} <span>/ {clock(end)}</span>
            </span>
          </div>
          <div>
            {!compact && (
              <label className="idle-label">
                <input
                  type="checkbox"
                  checked={skipIdle}
                  onChange={(event) => setSkipIdle(event.target.checked)}
                />{" "}
                Skip idle
              </label>
            )}
            <select
              value={speed}
              onChange={(event) => setSpeed(Number(event.target.value))}
              aria-label="Playback speed"
            >
              {[0.5, 1, 2, 4, 8].map((value) => (
                <option key={value} value={value}>
                  {value}×
                </option>
              ))}
            </select>
            {!compact && (
              <button
                className="icon-button"
                aria-label="Expand recording"
                onClick={() => {
                  void stage.current
                    ?.requestFullscreen?.()
                    .catch(() => undefined);
                }}
              >
                <Maximize2 size={16} />
              </button>
            )}
          </div>
        </div>
      </div>
      {!compact && data.gaps.length > 0 && (
        <p className="player-note">
          This recording has gaps. Playback skips to the next complete snapshot.
        </p>
      )}
    </div>
  );
});
