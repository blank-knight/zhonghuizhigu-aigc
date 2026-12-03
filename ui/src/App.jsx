import React, { useEffect, useRef, useState } from "react";

const API = "";

const VOICES = [
  { id: "zh-CN-YunxiNeural", name: "云希 · 男声口播" },
  { id: "zh-CN-YunjianNeural", name: "云健 · 浑厚男声" },
  { id: "zh-CN-XiaoxiaoNeural", name: "晓晓 · 女声" },
  { id: "zh-CN-YunyangNeural", name: "云扬 · 新闻男声" },
];

const STEPS = ["输入", "生成中", "完成"];

export default function App() {
  const [mode, setMode] = useState("text"); // text | link
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [voice, setVoice] = useState(VOICES[0].id);
  const [baseVideo, setBaseVideo] = useState("");
  const [uploading, setUploading] = useState(false);
  const [taskId, setTaskId] = useState(null);
  const [task, setTask] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [templates, setTemplates] = useState([]);
  const fileRef = useRef(null);
  const pollRef = useRef(0);

  const refreshList = async () => {
    try { setTasks(await (await fetch(API + "/api/tasks")).json()); } catch {}
  };
  useEffect(() => {
    (async () => {
      try { setTemplates(await (await fetch(API + "/api/templates")).json()); } catch {}
    })();
    refreshList();
    const t = setInterval(refreshList, 4000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    if (!taskId) return;
    pollRef.current = setInterval(async () => {
      try {
        const t = await (await fetch(`${API}/api/tasks/${taskId}`)).json();
        setTask(t);
        if (t.status === "done" || t.status === "error") {
          clearInterval(pollRef.current);
          refreshList();
        }
      } catch {}
    }, 1500);
    return () => clearInterval(pollRef.current);
  }, [taskId]);

  const submit = async () => {
    const body = { mode, voice, text, base_video: baseVideo };
    if (mode === "link") body.url = url;
    const r = await fetch(API + "/api/generate", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const d = await r.json();
    if (d.task_id) { setTask({ status: "queued", progress: 0, note: "" }); setTaskId(d.task_id); }
    else alert(d.detail || "提交失败");
  };

  const upload = async (f) => {
    if (!f) return;
    setUploading(true);
    const fd = new FormData();
    fd.append("file", f);
    try {
      const r = await fetch(API + "/api/upload", { method: "POST", body: fd });
      const d = await r.json();
      if (d.base_video) setBaseVideo(d.base_video);
      else alert(d.detail || "上传失败");
    } finally { setUploading(false); }
  };

  const step = task == null ? 0 : task.status === "done" ? 2 : 1;
  const busy = task && task.status === "running";

  return (
    <div style={{ ...shell, maxWidth: 980, margin: "0 auto", padding: "28px 20px 60px" }}>
      <header style={{ display: "flex", alignItems: "baseline", gap: 14, marginBottom: 26 }}>
        <h1 style={{ fontSize: 26, margin: 0, color: "#eaf2ff" }}>中汇智谷 AIGC</h1>
        <span style={{ color: "#7d8db1", fontSize: 14 }}>一键生成数字人口播视频</span>
      </header>

      {/* 步骤条 */}
      <div style={{ display: "flex", gap: 8, marginBottom: 24 }}>
        {STEPS.map((s, i) => (
          <div key={s} style={{ flex: 1, textAlign: "center", padding: "8px 0", borderRadius: 8,
            background: i <= step ? "linear-gradient(135deg,#2b6cff33,#2b6cff11)" : "#141a2a",
            border: `1px solid ${i <= step ? "#2b6cff66" : "#232b40"}`,
            color: i <= step ? "#9db9ff" : "#5d6880", fontWeight: 600, fontSize: 14 }}>
            {i + 1}. {s}
          </div>
        ))}
      </div>

      {step === 0 && (
        <section style={card}>
          <div style={{ display: "flex", gap: 10, marginBottom: 16 }}>
            {["text", "link"].map((m) => (
              <button key={m} onClick={() => setMode(m)} style={{
                ...btn, background: mode === m ? "#2b6cff" : "#1a2236", color: mode === m ? "#fff" : "#8ea3cc" }}>
                {m === "text" ? "📝 输入文案" : "🔗 贴爆款链接"}
              </button>
            ))}
          </div>

          {mode === "link" && (
            <input value={url} onChange={(e) => setUrl(e.target.value)}
              placeholder="粘贴抖音分享链接 https://v.douyin.com/…" style={{ ...input, marginBottom: 12 }} />
          )}
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={mode === "link" ? 4 : 7}
            placeholder={mode === "link" ? "输入要换成的新文案（替代原视频的口播内容）…" : "输入口播文案…"}
            style={{ ...input, resize: "vertical" }} />

          {mode === "text" && (
            <div style={{ display: "flex", gap: 8, margin: "10px 0 4px", flexWrap: "wrap" }}>
              {templates.map((t) => (
                <button key={t.id} onClick={() => setText(t.text)}
                  style={{ ...btn, background: "#1a2236", color: "#8ea3cc", fontSize: 13 }}>
                  ⚡ {t.title}
                </button>
              ))}
            </div>
          )}

          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", marginBottom: 16 }}>
            <select value={voice} onChange={(e) => setVoice(e.target.value)} style={{ ...input, width: 220 }}>
              {VOICES.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
            <button onClick={() => fileRef.current?.click()} disabled={uploading}
              style={{ ...btn, background: "#1a2236", color: "#8ea3cc" }}>
              {uploading ? "上传中…" : baseVideo ? `📹 已选底板: ${baseVideo.slice(0, 18)}…` : "📹 上传底板视频(可选)"}
            </button>
            <input ref={fileRef} type="file" accept="video/*" hidden
              onChange={(e) => upload(e.target.files?.[0])} />
            {!baseVideo && <span style={{ color: "#5d6880", fontSize: 13 }}>不传则用默认底板</span>}
          </div>

          <button onClick={submit} disabled={!text.trim() || (mode === "link" && !url.trim())}
            style={{ ...btn, background: "linear-gradient(135deg,#2b6cff,#7a3cff)", color: "#fff",
              fontSize: 17, padding: "13px 0", width: "100%", opacity: (!text.trim() || (mode === "link" && !url.trim())) ? 0.45 : 1 }}>
            ⚡ 一键生成
          </button>
        </section>
      )}

      {step >= 1 && task && (
        <section style={card}>
          <div style={{ fontSize: 17, fontWeight: 700, marginBottom: 14, color: "#eaf2ff" }}>
            {task.status === "done" ? "✅ 生成完成" : task.status === "error" ? "❌ 出错了" : "🎬 生成中…"}
          </div>
          <div style={{ background: "#141a2a", borderRadius: 8, height: 14, overflow: "hidden", marginBottom: 10 }}>
            <div style={{ width: `${task.progress}%`, height: "100%",
              background: "linear-gradient(90deg,#2b6cff,#7a3cff)", transition: "width .6s" }} />
          </div>
          <div style={{ color: "#7d8db1", fontSize: 14, marginBottom: 18 }}>{task.note}</div>

          {task.status === "done" && (
            <>
              <video controls autoplay style={{ width: "100%", maxHeight: 460, borderRadius: 10, background: "#000" }}
                src={`${API}/api/media/${taskId}/final.mp4`} />
              <div style={{ display: "flex", gap: 10, marginTop: 14 }}>
                <a href={`${API}/api/media/${taskId}/final.mp4`} download
                  style={{ ...btn, background: "#1a2236", color: "#9db9ff", textDecoration: "none", textAlign: "center" }}>
                  ⬇ 下载成片
                </a>
                <button onClick={() => { setTask(null); setTaskId(null); setText(""); setUrl(""); setBaseVideo(""); }}
                  style={{ ...btn, background: "#2b6cff", color: "#fff" }}>↻ 再来一条</button>
              </div>
            </>
          )}
          {task.status === "error" && (
            <button onClick={() => { setTask(null); setTaskId(null); }}
              style={{ ...btn, background: "#2b6cff", color: "#fff" }}>↻ 返回重试</button>
          )}
        </section>
      )}

      <section style={{ ...card, marginTop: 22 }}>
        <div style={{ fontWeight: 700, marginBottom: 12, color: "#9db9ff" }}>📁 作品列表</div>
        {tasks.length === 0 && <div style={{ color: "#5d6880", fontSize: 14 }}>暂无作品</div>}
        {tasks.map((t) => (
          <div key={t.id} style={{ display: "flex", alignItems: "center", gap: 12,
            padding: "10px 12px", borderBottom: "1px solid #1c2438", fontSize: 14 }}>
            <span style={{ color: t.status === "done" ? "#5adb9a" : t.status === "error" ? "#ff7a7a" : "#9db9ff" }}>
              {t.status === "done" ? "●" : t.status === "error" ? "✕" : "◐"}
            </span>
            <span style={{ color: "#8ea3cc", flex: 1 }}>{t.id}</span>
            <span style={{ color: "#5d6880" }}>{t.note?.slice(0, 24)}</span>
            {t.status === "done" && (
              <a href={`${API}/api/media/${t.id}/final.mp4`} target="_blank"
                style={{ color: "#2b6cff" }}>播放</a>
            )}
          </div>
        ))}
      </section>
    </div>
  );
}

const shell = {
  minHeight: "100vh",
  fontFamily: "-apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif",
  background: "radial-gradient(1200px 600px at 20% -10%, #16213f 0%, #0b0f1c 55%)",
  color: "#eaf2ff",
};
const card = {
  background: "rgba(20,26,42,.72)", border: "1px solid #232b40", borderRadius: 14,
  padding: 22, backdropFilter: "blur(6px)",
};
const btn = {
  border: "none", borderRadius: 8, padding: "10px 16px", cursor: "pointer",
  fontWeight: 600, fontSize: 14,
};
const input = {
  width: "100%", boxSizing: "border-box", background: "#101625", color: "#eaf2ff",
  border: "1px solid #2a3450", borderRadius: 8, padding: "11px 13px", fontSize: 15,
  outline: "none",
};
