# -*- coding: utf-8 -*-
"""展示页「03 录音转文字」任务卡：从「示例演示动画」改成「点开直接试用」。

在昨天的真实录屏版（_stock_out/welcome.real.html）之上改：
  - 任务卡 03 文案：改成「点开就试 / 在线试用」
  - 弹窗 DEMOS[2]：换成在线试用面板 —— 点击麦克风录音（MediaRecorder + 实时音波动画），
    或选一个音频文件；POST /api/v1/dictation（本机 faster-whisper），展示真实转写结果
  - 弹窗关闭时停止录音、释放麦克风、中止进行中的请求
  - 独立预览文件（file://）打不开本机接口：显示提示卡片 + 一键打开服务内同款预览
  - welcome-i18n.js 同步新增/修改中英词条

产出：
  _stock_out/welcome.try.html            （待用户确认后再覆盖 frontend/public/welcome.html）
  _stock_out/welcome-i18n.try.js
  <chat>/展示页-录音试用-预览.html        独立预览（file://）
  frontend/dist/preview-welcome.html     同源可试用版预览（https://127.0.0.1:8000/preview-welcome.html）
"""
import os
import re

ROOT = r"C:\Users\Lenovo\office-agent"
OUT = os.path.join(ROOT, "_stock_out")
SRC_HTML = os.path.join(OUT, "welcome.real.html")
SRC_I18N = os.path.join(ROOT, "frontend", "public", "welcome-i18n.js")
PREVIEW = r"C:\Users\Lenovo\Doubao\chats\2026-12-16\new-chat\展示页-录音试用-预览.html"
DIST_PREVIEW = os.path.join(ROOT, "frontend", "dist", "preview-welcome.html")


def must_replace(text, old, new, label):
    n = text.count(old)
    if n != 1:
        raise SystemExit(f"[FAIL] {label}: expected 1 occurrence, found {n}")
    return text.replace(old, new)


html = open(SRC_HTML, encoding="utf-8").read()

# ---------------------------------------------------------------------------
# 1) CSS：把旧「示例演示 · 录音转文字」的样式换成在线试用面板的样式
# ---------------------------------------------------------------------------
NEW_CSS = r"""/* demo 03: try-it audio → text */
.dm-try{display:flex;flex-direction:column;gap:14px}
.dm-try-box{position:relative;display:flex;align-items:center;gap:18px;padding:20px 22px;border-radius:18px;border:1px solid var(--line);background:linear-gradient(160deg,#FBFCFE 0%,#F1F5FA 100%);overflow:hidden}
.dm-try-box::before{content:'';position:absolute;inset:-60% -10%;background:radial-gradient(closest-side,rgba(95,124,190,.24),transparent 72%);opacity:0;transition:opacity .5s ease;pointer-events:none}
.dm-try[data-phase="recording"] .dm-try-box::before{opacity:1}
.dm-try[data-phase="transcribing"] .dm-try-box::before{opacity:.55}
.dm-try-mic{position:relative;z-index:1;flex:0 0 auto;width:64px;height:64px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(150deg,#3D5896,#5F7CBE);color:#fff;border:none;cursor:pointer;box-shadow:0 16px 30px -14px rgba(46,70,126,.65);transition:transform .25s var(--ease),box-shadow .25s,filter .25s}
.dm-try-mic:hover{transform:translateY(-2px) scale(1.03)}
.dm-try-mic:active{transform:scale(.96)}
.dm-try-mic:focus-visible{outline:3px solid rgba(95,124,190,.45);outline-offset:3px}
.dm-try-mic svg{width:26px;height:26px;grid-area:1/1;transition:opacity .2s,transform .25s var(--ease)}
.dm-try-mic .ic-stop{width:22px;height:22px;opacity:0;transform:scale(.6)}
.dm-try[data-phase="recording"] .dm-try-mic{background:linear-gradient(150deg,#C0453F,#E0685F);animation:tryPulse 1.6s ease-out infinite}
.dm-try[data-phase="recording"] .dm-try-mic .ic-mic{opacity:0;transform:scale(.6)}
.dm-try[data-phase="recording"] .dm-try-mic .ic-stop{opacity:1;transform:none}
.dm-try[data-phase="requesting"] .dm-try-mic,.dm-try[data-phase="transcribing"] .dm-try-mic{cursor:progress;filter:saturate(.55) brightness(1.06)}
.dm-try[data-phase="requesting"] .dm-try-mic svg,.dm-try[data-phase="transcribing"] .dm-try-mic svg{opacity:.5}
@keyframes tryPulse{0%{box-shadow:0 0 0 0 rgba(220,96,86,.45),0 16px 30px -14px rgba(46,70,126,.65)}100%{box-shadow:0 0 0 18px rgba(220,96,86,0),0 16px 30px -14px rgba(46,70,126,.65)}}
.dm-try-main{flex:1;min-width:0;position:relative;z-index:1}
.dm-try-state{font-size:16px;font-weight:800;letter-spacing:-.01em;color:var(--ink);line-height:1.35}
.dm-try-sub{margin-top:4px;font-size:12px;line-height:1.6;color:var(--muted)}
.dm-try-wave{display:flex;align-items:center;gap:2px;height:34px;margin-top:10px}
.dm-try-wave i{flex:1;height:100%;border-radius:2px;background:rgba(62,90,154,.28);transform-origin:50% 50%;transform:scaleY(.2)}
.dm-try[data-phase="recording"] .dm-try-wave i{background:rgba(62,90,154,.8)}
.dm-try[data-phase="transcribing"] .dm-try-wave i{background:linear-gradient(180deg,rgba(95,124,190,.8),rgba(95,124,190,.25));animation:tryShimmer 1.1s ease-in-out infinite alternate}
.dm-try-wave i:nth-child(4n+1){animation-delay:.12s}
.dm-try-wave i:nth-child(4n+2){animation-delay:.3s}
.dm-try-wave i:nth-child(4n+3){animation-delay:.48s}
@keyframes tryShimmer{from{opacity:.32}to{opacity:1}}
.dm-try-timer{position:relative;z-index:1;flex:0 0 auto;min-width:66px;text-align:right;font-family:var(--mono);font-size:21px;font-weight:600;color:var(--brand-deep);letter-spacing:.02em;font-variant-numeric:tabular-nums;opacity:.26;transition:opacity .3s}
.dm-try[data-phase="recording"] .dm-try-timer,.dm-try[data-phase="transcribing"] .dm-try-timer{opacity:1}
.dm-try-alt{display:flex;align-items:center;gap:12px;flex-wrap:wrap;font-size:12.5px;color:var(--muted)}
.dm-try-file{position:relative;display:inline-flex;align-items:center;gap:7px;padding:8px 15px;border-radius:999px;border:1px solid rgba(62,90,154,.34);background:#fff;color:var(--brand-deep-2);font-weight:700;font-size:12.5px;cursor:pointer;transition:border-color .25s,box-shadow .25s,transform .25s var(--ease)}
.dm-try-file:hover{border-color:rgba(62,90,154,.7);box-shadow:0 10px 22px -14px rgba(46,70,126,.5);transform:translateY(-1px)}
.dm-try-file:focus-within{outline:3px solid rgba(95,124,190,.4);outline-offset:2px}
.dm-try-file input{position:absolute;width:1px;height:1px;opacity:0;pointer-events:none}
.dm-try-file svg{width:14px;height:14px}
.dm-try-hint{font-family:var(--mono);font-size:10.5px;letter-spacing:.04em;color:var(--muted);opacity:.85}
.dm-try-err{padding:12px 15px;border-radius:13px;border:1px solid rgba(214,96,86,.32);background:#FDF3F1;color:#8F3A31;font-size:13px;line-height:1.65}
.dm-try-err a{color:#8F3A31;text-decoration:underline;font-weight:700}
.dm-try-res{padding:16px 18px;border-radius:16px;border:1px solid var(--line);background:#fff;box-shadow:var(--shadow-s);animation:ocrIn .5s var(--ease) both}
.dm-try-res-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.dm-try-res-tt{font-size:13px;font-weight:800;letter-spacing:.02em;color:var(--ink)}
.dm-try-meta{flex:1;min-width:0;display:flex;gap:6px;flex-wrap:wrap}
.dm-try-meta span{font-family:var(--mono);font-size:10.5px;letter-spacing:.04em;padding:4px 9px;border-radius:999px;border:1px solid var(--line-2);background:#F7F9FB;color:#51617A}
.dm-try-copy{flex:0 0 auto;padding:6px 13px;border-radius:999px;border:1px solid rgba(62,90,154,.3);background:#fff;color:var(--brand-deep-2);font-size:12px;font-weight:700;cursor:pointer;transition:background .2s,border-color .2s}
.dm-try-copy:hover{background:#F3F6FB;border-color:rgba(62,90,154,.6)}
.dm-try-text{margin:12px 0 0;padding:14px 16px;border-radius:13px;background:#F7F9FB;border:1px solid var(--line);font-size:15px;line-height:1.85;color:var(--ink);white-space:pre-wrap;word-break:break-word;min-height:52px}
.dm-try-fm{display:flex;gap:16px;align-items:flex-start;padding:22px;border-radius:18px;border:1px solid var(--line);background:linear-gradient(160deg,#FBFCFE 0%,#F1F5FA 100%)}
.dm-try-fm-ico{flex:0 0 auto;width:52px;height:52px;border-radius:16px;display:grid;place-items:center;background:linear-gradient(150deg,#3D5896,#5F7CBE);color:#fff;box-shadow:0 14px 26px -14px rgba(46,70,126,.6)}
.dm-try-fm-ico svg{width:24px;height:24px}
.dm-try-fm-tx b{display:block;font-size:16px;font-weight:800;color:var(--ink)}
.dm-try-fm-tx p{margin-top:6px;font-size:13px;line-height:1.75;color:var(--ink-2)}
.dm-try-fm-btn{display:inline-flex;align-items:center;margin-top:12px;padding:10px 18px;border-radius:999px;background:linear-gradient(150deg,#3D5896,#5F7CBE);color:#fff;font-size:13px;font-weight:700;text-decoration:none;box-shadow:0 14px 26px -14px rgba(46,70,126,.65);transition:transform .25s var(--ease)}
.dm-try-fm-btn:hover{transform:translateY(-1px)}
@media (max-width:640px){.dm-try-box{padding:16px;gap:12px}.dm-try-timer{font-size:17px;min-width:0}.dm-try-mic{width:56px;height:56px}}
/* demo 06: file list */
"""
html, n = re.subn(r"/\* demo 03: transcript \*/.*?(?=/\* demo 06: file list \*/)", lambda m: NEW_CSS, html, count=1, flags=re.S)
assert n == 1, "demo03 css block not replaced"

# ---------------------------------------------------------------------------
# 2) 任务卡 03 的卡片文案
# ---------------------------------------------------------------------------
card_pairs = [
    ('aria-label="任务卡 03，录音转写：一句“把这段评审会录音转成文字，标出谁在说话”，3 分 41 秒录音转出 1,240 字。点开看效果"',
     'aria-label="任务卡 03，录音转文字：点开直接试用，录一段话或选一个音频文件，本机转成文字。"'),
    ('<p class="hcard-quote">“把这段评审会录音转成文字，标出谁在说话。”</p>',
     '<p class="hcard-quote">“把这段录音转成文字。”</p>'),
    ('<div class="hcard-proof"><b>1,240 字<small>3 分 41 秒录音</small></b><span class="hcard-tag">听写</span></div>',
     '<div class="hcard-proof"><b>点开就试<small>录一段或选音频文件</small></b><span class="hcard-tag">在线试用</span></div>'),
]
for old, new in card_pairs:
    html = must_replace(html, old, new, "card03 " + old[:36])

# ---------------------------------------------------------------------------
# 3) JS：在线试用面板（放在 dmVideo 之后、DEMOS 之前）
# ---------------------------------------------------------------------------
TRY_JS = r"""  /* ---- 03 录音转文字 · 在线试用（调本机 /api/v1/dictation，faster-whisper） ---- */
  var TRY_FILE_MODE = location.protocol === 'file:';
  var TRY_PREVIEW_URL = 'https://127.0.0.1:8000/preview-welcome.html';

  function tryEn(){
    return document.documentElement.lang === 'en' || /(^|\s)lang-en(\s|$)/.test(document.documentElement.className);
  }

  function dmTryFileMode(){
    return '<div class="dm-try-fm"><div class="dm-try-fm-ico" aria-hidden="true">' +
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3M8.5 21h7"/></svg></div>' +
      '<div class="dm-try-fm-tx"><b>这是独立预览文件</b><p>录音和转写要调用本机服务。点下面的按钮，在服务页面里打开这个预览（同一份文件、同一份代码，无需改动任何源码）就能直接试用。</p>' +
      '<a class="dm-try-fm-btn" href="' + TRY_PREVIEW_URL + '" target="_blank" rel="noopener">打开可试用版预览 →</a></div></div>';
  }

  function dmTryAudio(){
    if(TRY_FILE_MODE) return dmTryFileMode();
    var bars = '';
    for(var i = 0; i < 60; i++) bars += '<i></i>';
    return '<div class="dm-try" id="dmTry" data-phase="idle">' +
      '<div class="dm-try-box">' +
        '<button type="button" class="dm-try-mic" id="dmTryMic" aria-label="开始录音">' +
          '<svg class="ic-mic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3M8.5 21h7"/></svg>' +
          '<svg class="ic-stop" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="2.2"/></svg>' +
        '</button>' +
        '<div class="dm-try-main">' +
          '<div class="dm-try-state" id="dmTryState">点一下麦克风，说句话试试</div>' +
          '<div class="dm-try-wave" id="dmTryWave" aria-hidden="true">' + bars + '</div>' +
          '<div class="dm-try-sub" id="dmTrySub">录完自动转成文字 · 最长 60 秒 · 音频只在本机内存里转写，不落盘、不上云</div>' +
        '</div>' +
        '<div class="dm-try-timer" id="dmTryTimer" aria-hidden="true">00:00</div>' +
      '</div>' +
      '<div class="dm-try-alt">' +
        '<span>没有麦克风，或手边有音频文件？</span>' +
        '<label class="dm-try-file"><input type="file" id="dmTryFile" accept="audio/*,.wav,.mp3,.m4a,.ogg,.webm,.flac" /><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4M7.5 8.5L12 4l4.5 4.5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg><span>选一个音频文件转写</span></label>' +
        '<span class="dm-try-hint">wav / mp3 / m4a / webm / ogg · ≤ 25 MB</span>' +
      '</div>' +
      '<div class="dm-try-err" id="dmTryErr" data-no-i18n hidden></div>' +
      '<div class="dm-try-res" id="dmTryRes" hidden>' +
        '<div class="dm-try-res-head"><span class="dm-try-res-tt">转写结果</span><span class="dm-try-meta" id="dmTryMeta" data-no-i18n></span><button type="button" class="dm-try-copy" id="dmTryCopy">复制</button></div>' +
        '<p class="dm-try-text" id="dmTryText" data-no-i18n></p>' +
      '</div>' +
    '</div>';
  }

  function initTryAudio(){
    var root = document.getElementById('dmTry');
    if(!root) return;
    var mic = document.getElementById('dmTryMic');
    var stateEl = document.getElementById('dmTryState');
    var subEl = document.getElementById('dmTrySub');
    var wave = document.getElementById('dmTryWave');
    var timerEl = document.getElementById('dmTryTimer');
    var fileIn = document.getElementById('dmTryFile');
    var errEl = document.getElementById('dmTryErr');
    var resEl = document.getElementById('dmTryRes');
    var textEl = document.getElementById('dmTryText');
    var metaEl = document.getElementById('dmTryMeta');
    var copyBtn = document.getElementById('dmTryCopy');
    var bars = wave ? Array.prototype.slice.call(wave.children) : [];
    var MAX_SEC = 60;
    var st = { phase: 'idle', recorder: null, stream: null, ac: null, analyser: null, raf: 0, chunks: [], t0: 0, tick: 0, abort: null, lastText: '', autoStopped: false };
    var IDLE_T = '点一下麦克风，说句话试试';
    var IDLE_S = '录完自动转成文字 · 最长 60 秒 · 音频只在本机内存里转写，不落盘、不上云';

    function setPhase(p){
      st.phase = p;
      root.setAttribute('data-phase', p);
      mic.setAttribute('aria-label', p === 'recording' ? '停止并转写' : (p === 'transcribing' || p === 'requesting') ? '正在转写' : '开始录音');
    }
    function setState(t, s){ stateEl.textContent = t; if(s !== undefined) subEl.textContent = s; }
    function showErr(msg){ errEl.hidden = !msg; if(msg) errEl.textContent = msg; else errEl.textContent = ''; }
    function fmt(sec){ sec = Math.max(0, Math.floor(sec)); return ('0' + Math.floor(sec / 60)).slice(-2) + ':' + ('0' + (sec % 60)).slice(-2); }
    function paintWave(seed){
      for(var i = 0; i < bars.length; i++){
        var h = 0.16 + 0.56 * Math.abs(Math.sin(i * 0.58 + seed) * Math.cos(i * 0.23 + 0.9));
        bars[i].style.transform = 'scaleY(' + h.toFixed(2) + ')';
      }
    }
    paintWave(0.4);

    function releaseAudio(){
      try{ if(st.raf) cancelAnimationFrame(st.raf); }catch(e){}
      st.raf = 0;
      try{ if(st.stream) st.stream.getTracks().forEach(function(t){ t.stop(); }); }catch(e){}
      st.stream = null;
      try{ if(st.ac && st.ac.close) st.ac.close(); }catch(e){}
      st.ac = null; st.analyser = null;
    }

    function liveLoop(){
      if(st.phase !== 'recording') return;
      if(st.analyser){
        var arr = new Uint8Array(st.analyser.frequencyBinCount);
        st.analyser.getByteFrequencyData(arr);
        var usable = Math.min(arr.length, 64);
        var n = bars.length;
        var now = Date.now() / 140;
        for(var i = 0; i < n; i++){
          var v = arr[Math.floor(i / n * usable)] / 255;
          var h = 0.06 + 0.94 * Math.pow(v, 1.2) * (0.72 + 0.5 * Math.abs(Math.sin(i * 0.85 + now)));
          bars[i].style.transform = 'scaleY(' + Math.min(1, h).toFixed(3) + ')';
        }
      }
      st.raf = requestAnimationFrame(liveLoop);
    }

    function extOf(type){
      type = type || '';
      if(type.indexOf('ogg') >= 0) return 'ogg';
      if(type.indexOf('mp4') >= 0 || type.indexOf('m4a') >= 0) return 'm4a';
      if(type.indexOf('wav') >= 0) return 'wav';
      if(type.indexOf('mpeg') >= 0 || type.indexOf('mp3') >= 0) return 'mp3';
      return 'webm';
    }

    function startRecording(){
      showErr('');
      if(!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === 'undefined'){
        showErr(tryEn() ? 'This browser can’t record locally — pick an audio file instead.' : '这个浏览器不能本地录音，换一个音频文件试试。');
        return;
      }
      resEl.hidden = true;
      setPhase('requesting');
      setState('正在打开麦克风…', '浏览器会问你要不要允许使用麦克风');
      navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }).then(function(stream){
        if(st.phase !== 'requesting'){ stream.getTracks().forEach(function(t){ t.stop(); }); return; }
        st.stream = stream;
        var mime = '';
        var cands = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];
        for(var i = 0; i < cands.length; i++){
          try{ if(MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(cands[i])){ mime = cands[i]; break; } }catch(e){}
        }
        var rec;
        try{ rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream); }
        catch(e){ rec = new MediaRecorder(stream); }
        st.recorder = rec; st.chunks = []; st.autoStopped = false;
        rec.ondataavailable = function(ev){ if(ev.data && ev.data.size) st.chunks.push(ev.data); };
        rec.onstop = onRecorderStop;
        try{
          var AC = window.AudioContext || window.webkitAudioContext;
          st.ac = new AC();
          var src = st.ac.createMediaStreamSource(stream);
          st.analyser = st.ac.createAnalyser();
          st.analyser.fftSize = 256;
          st.analyser.smoothingTimeConstant = 0.72;
          src.connect(st.analyser);
        }catch(e){ st.analyser = null; }
        rec.start(250);
        st.t0 = Date.now();
        timerEl.textContent = '00:00';
        setPhase('recording');
        setState('正在听… 说完点一下停止', '音频只在本机处理 · 关掉弹窗或满 60 秒会自动停止');
        st.tick = setInterval(function(){
          var el = (Date.now() - st.t0) / 1000;
          timerEl.textContent = fmt(el);
          if(el >= MAX_SEC) stopRecording(true);
        }, 200);
        st.raf = requestAnimationFrame(liveLoop);
      }).catch(function(err){
        setPhase('idle');
        paintWave(1.2);
        var name = (err && err.name) || '';
        if(name === 'NotAllowedError' || name === 'SecurityError') showErr(tryEn() ? 'Microphone permission was not granted — allow it from the address bar, or pick an audio file instead.' : '没有拿到麦克风权限：点地址栏的麦克风图标允许后再试，或直接选一个音频文件。');
        else if(name === 'NotFoundError' || name === 'DevicesNotFoundError') showErr(tryEn() ? 'No microphone found — plug one in or pick an audio file.' : '没找到麦克风：插上麦克风，或直接选一个音频文件。');
        else if(name === 'NotReadableError') showErr(tryEn() ? 'The microphone is busy in another app — close it and retry.' : '麦克风被其它程序占用了，关掉录音或会议软件后再试。');
        else showErr((tryEn() ? 'Couldn’t open the microphone: ' : '打不开麦克风：') + (err && err.message ? err.message : name));
        setState(IDLE_T, IDLE_S);
      });
    }

    function stopRecording(auto){
      if(st.phase !== 'recording') return;
      clearInterval(st.tick); st.tick = 0;
      cancelAnimationFrame(st.raf); st.raf = 0;
      st.autoStopped = !!auto;
      setPhase('transcribing');
      try{ st.recorder.stop(); }catch(e){ onRecorderStop(); }
    }

    function onRecorderStop(){
      var elapsed = (Date.now() - st.t0) / 1000;
      var rec = st.recorder;
      releaseAudio();
      if(!rec || rec.state === 'inactive'){
        // 已经停完；仍走下面的逻辑处理 chunks
      }
      if(!st.autoStopped && elapsed < 0.6){
        st.chunks = [];
        setPhase('idle');
        timerEl.textContent = '00:00';
        paintWave(1.2);
        setState(IDLE_T, IDLE_S);
        showErr(tryEn() ? 'That was too short — speak for at least half a second, then stop.' : '录音太短了：至少说半秒再点停止。');
        return;
      }
      var type = (rec && rec.mimeType) || 'audio/webm';
      var blob = null;
      try{ blob = new Blob(st.chunks, { type: type }); }catch(e){}
      st.chunks = [];
      if(!blob || !blob.size){
        setPhase('idle'); paintWave(1.2); timerEl.textContent = '00:00';
        setState(IDLE_T, IDLE_S);
        showErr(tryEn() ? 'Recording came back empty — try again.' : '这段录音是空的，重录一次试试。');
        return;
      }
      transcribe(blob, 'dictation.' + extOf(type));
    }

    function transcribe(blob, filename){
      setPhase('transcribing');
      setState('正在本机转写，稍等几秒…', 'faster-whisper · 音频不落盘、不上云');
      showErr('');
      resEl.hidden = true;
      var t0 = Date.now();
      timerEl.textContent = '00:00';
      var tick = setInterval(function(){ timerEl.textContent = fmt((Date.now() - t0) / 1000); }, 200);
      var ctrl = new AbortController();
      st.abort = ctrl;
      var to = setTimeout(function(){ try{ ctrl.abort(); }catch(e){} }, 240000);
      var fd = new FormData();
      fd.append('file', blob, filename);
      fetch('/api/v1/dictation', { method: 'POST', body: fd, signal: ctrl.signal, credentials: 'same-origin', headers: { 'Accept': 'application/json' } })
        .then(function(res){ return res.text().then(function(t){ var j = null; try{ j = JSON.parse(t); }catch(e){} return { status: res.status, j: j }; }); })
        .then(function(r){
          clearInterval(tick); clearTimeout(to); st.abort = null;
          if(r.status >= 200 && r.status < 300 && r.j && typeof r.j.text === 'string'){
            showResult(r.j.text, r.j.meta || {});
          } else {
            var msg = '';
            if(r.j && r.j.error && r.j.error.message) msg = r.j.error.message;
            else if(r.j && r.j.detail) msg = (typeof r.j.detail === 'string') ? r.j.detail : JSON.stringify(r.j.detail);
            else if(r.status === 401) msg = '登录已失效，请重新登录';
            else if(r.status === 404) msg = tryEn() ? 'Dictation endpoint not found on this server (is the backend up to date?)' : '这个服务里没有找到听写接口（后端版本可能偏旧）。';
            else msg = 'HTTP ' + r.status;
            fail(r.status, msg);
          }
        })
        .catch(function(err){
          clearInterval(tick); clearTimeout(to); st.abort = null;
          if(err && err.name === 'AbortError') fail(0, tryEn() ? 'Transcription timed out — try a shorter clip.' : '转写超时了，换一段短一点的录音再试。');
          else fail(-1, tryEn() ? 'Could not reach the local service — is the Office Agent backend running?' : '连不上本机服务：确认 Office Agent 后端在运行，再试一次。');
        });
    }

    function fail(status, msg){
      setPhase('idle');
      timerEl.textContent = '00:00';
      paintWave(1.2);
      var en = tryEn();
      errEl.textContent = '';
      if(status === 401 && !TRY_FILE_MODE){
        errEl.appendChild(document.createTextNode(en ? 'Session expired — ' : '登录已失效：'));
        var a = document.createElement('a');
        a.href = '/login';
        a.textContent = en ? 'sign in' : '先登录';
        errEl.appendChild(a);
        errEl.appendChild(document.createTextNode(en ? ', then come back and try again.' : '，再回来试。'));
        errEl.hidden = false;
        setState(IDLE_T, IDLE_S);
        return;
      }
      var plain = (status === 422 || status === 413 || status === 503 || status === 404 || status <= 0);
      var prefix = plain ? '' : (en ? 'Something went wrong: ' : '出了点问题：');
      errEl.textContent = prefix + msg;
      errEl.hidden = false;
      setState(IDLE_T, IDLE_S);
    }

    function showResult(text, meta){
      setPhase('idle');
      var en = tryEn();
      var dur = typeof meta.duration === 'number' ? meta.duration : null;
      var el = typeof meta.elapsed_ms === 'number' ? meta.elapsed_ms / 1000 : null;
      var chars = text.replace(/\s+/g, '').length;
      var chips = [];
      if(dur !== null) chips.push(en ? dur.toFixed(1) + 's audio' : '音频 ' + dur.toFixed(1) + ' 秒');
      if(el !== null) chips.push(en ? 'transcribed in ' + el.toFixed(1) + 's' : '转写用时 ' + el.toFixed(1) + ' 秒');
      var dev = meta.device === 'cuda' ? 'GPU' : 'CPU';
      chips.push((meta.model ? meta.model + ' · ' : '') + dev);
      chips.push(en ? chars + ' chars' : chars + ' 字');
      chips.push(en ? 'on-device · not uploaded' : '本机转写 · 未上传');
      metaEl.textContent = '';
      chips.forEach(function(c){ var sp = document.createElement('span'); sp.textContent = c; metaEl.appendChild(sp); });
      textEl.textContent = text;
      resEl.hidden = false;
      st.lastText = text;
      copyBtn.textContent = '复制';
      timerEl.textContent = fmt(dur !== null ? dur : 0);
      paintWave(2.1);
      setState('转写完成，换一段再试试', '结果来自本机 faster-whisper 真实转写 · 音频不落盘、不上云');
    }

    function fallbackCopy(txt){
      try{
        var ta = document.createElement('textarea');
        ta.value = txt; ta.setAttribute('readonly', '');
        ta.style.position = 'fixed'; ta.style.left = '-9999px';
        document.body.appendChild(ta); ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }catch(e){}
    }

    mic.addEventListener('click', function(){
      if(st.phase === 'idle') startRecording();
      else if(st.phase === 'recording') stopRecording(false);
    });

    fileIn.addEventListener('change', function(){
      var f = fileIn.files && fileIn.files[0];
      fileIn.value = '';
      if(!f) return;
      if(st.phase !== 'idle'){ showErr(tryEn() ? 'Wait for the current one to finish first.' : '等这段处理完再选下一个文件。'); return; }
      if(f.size > 25 * 1024 * 1024){ showErr(tryEn() ? 'That file is over 25 MB — try a shorter clip.' : '文件超过 25 MB 了，换一段短一点的音频。'); return; }
      transcribe(f, f.name || ('audio.' + extOf(f.type)));
    });

    copyBtn.addEventListener('click', function(){
      var txt = st.lastText || '';
      if(!txt) return;
      function done(){
        copyBtn.textContent = '已复制';
        setTimeout(function(){ copyBtn.textContent = '复制'; }, 1500);
      }
      if(navigator.clipboard && navigator.clipboard.writeText){
        navigator.clipboard.writeText(txt).then(done, function(){ fallbackCopy(txt); done(); });
      } else { fallbackCopy(txt); done(); }
    });

    setPhase('idle');
    window.__dmTryCleanup = function(){
      try{ if(st.tick) clearInterval(st.tick); }catch(e){}
      st.tick = 0;
      try{
        if(st.recorder && st.recorder.state !== 'inactive'){
          st.autoStopped = true;
          st.recorder.onstop = null;
          st.recorder.ondataavailable = null;
          st.recorder.stop();
        }
      }catch(e){}
      st.recorder = null; st.chunks = [];
      try{ if(st.abort) st.abort.abort(); }catch(e){}
      st.abort = null;
      releaseAudio();
    };
  }

"""
anchor = "  var DEMOS = ["
html = must_replace(html, anchor, TRY_JS + anchor, "insert TRY_JS")

# ---------------------------------------------------------------------------
# 4) DEMOS[2] 换成在线试用
# ---------------------------------------------------------------------------
NEW_DEMO3 = """    { k:'03 / 在线试用 · 录音转文字', t:'录音转文字', q:'“把这段录音转成文字。”',
      html:function(){ return dmTryAudio(); },
      init:function(){ initTryAudio(); },
      foot:'在线试用：直接调用本机的语音转写接口（faster-whisper）。录音只在本机内存里过一遍，不落盘、不上云；关掉弹窗录音就停。' },
"""
html, n = re.subn(
    r"    \{ k:'03 / 示例演示 · 录音转文字'.*?foot:'示例演示：文字和说话人是示例内容。真实使用时会把整段录音逐字写出来，并标清每句话是谁说的、从第几秒开始。' \},\n",
    lambda m: NEW_DEMO3,
    html, count=1, flags=re.S,
)
assert n == 1, "DEMOS[2] not replaced"

# ---------------------------------------------------------------------------
# 5) closeDemo：关弹窗时收掉录音 / 麦克风 / 进行中的请求
# ---------------------------------------------------------------------------
old_close = """  function closeDemo(){
    if(!demoModal || !demoModal.classList.contains('open')) return;
    stopDemoTimers();
"""
new_close = """  function closeDemo(){
    if(!demoModal || !demoModal.classList.contains('open')) return;
    stopDemoTimers();
    if(window.__dmTryCleanup){ try{ window.__dmTryCleanup(); }catch(e){} window.__dmTryCleanup = null; }
"""
html = must_replace(html, old_close, new_close, "closeDemo hook")

open(os.path.join(OUT, "welcome.try.html"), "w", encoding="utf-8").write(html)
print("staged welcome.try.html:", len(html))

# ---------------------------------------------------------------------------
# 6) welcome-i18n.js
# ---------------------------------------------------------------------------
js = open(SRC_I18N, encoding="utf-8").read()

old_card03 = """    '任务卡 03，录音转写：一句“把这段评审会录音转成文字，标出谁在说话”，3 分 41 秒录音转出 1,240 字。点开看效果':
      'Task card 03, transcribe audio: “turn this review meeting recording into text and label the speakers” turns 3:41 of audio into 1,240 characters. Click to preview.',
"""
new_card03 = """    '任务卡 03，录音转文字：点开直接试用，录一段话或选一个音频文件，本机转成文字。':
      'Task card 03, audio to text: open to try it right away — record a sentence or pick an audio file, and it transcribes on this computer.',
"""
js = must_replace(js, old_card03, new_card03, "i18n card03 aria")

old_q = """    '“把这段评审会录音转成文字，标出谁在说话。”':
      '“Transcribe this review meeting recording and label the speakers.”',
    '1,240 字': '1,240 chars',
    '3 分 41 秒录音': '3:41 audio',
    '听写': 'Dictate',
"""
new_q = """    '“把这段录音转成文字。”': '“Turn this recording into text.”',
    '点开就试': 'Try it live',
    '录一段或选音频文件': 'Record or pick an audio file',
    '在线试用': 'Live try-out',
    '听写': 'Dictate',
"""
js = must_replace(js, old_q, new_q, "i18n card03 quote/proof")

old_k = """    '03 / 示例演示 · 录音转文字': '03 / Sample demo · Audio to text',
"""
new_k = """    '03 / 示例演示 · 录音转文字': '03 / Sample demo · Audio to text',
    '03 / 在线试用 · 录音转文字': '03 / Live try-out · Audio to text',
    '在线试用：直接调用本机的语音转写接口（faster-whisper）。录音只在本机内存里过一遍，不落盘、不上云；关掉弹窗录音就停。':
      'Live try-out: calls this computer’s local speech-to-text endpoint (faster-whisper). Audio passes through memory only — never saved to disk or uploaded; closing the dialog stops recording.',
    '点一下麦克风，说句话试试': 'Tap the mic and say a sentence',
    '录完自动转成文字 · 最长 60 秒 · 音频只在本机内存里转写，不落盘、不上云':
      'Transcribes automatically when you stop · up to 60 s · audio stays in local memory, never saved or uploaded',
    '正在打开麦克风…': 'Opening the microphone…',
    '浏览器会问你要不要允许使用麦克风': 'Your browser will ask for microphone permission',
    '正在听… 说完点一下停止': 'Listening… tap again to stop',
    '音频只在本机处理 · 关掉弹窗或满 60 秒会自动停止': 'Processed on this computer only · stops when you close the dialog or at 60 s',
    '正在本机转写，稍等几秒…': 'Transcribing on this computer — a few seconds…',
    'faster-whisper · 音频不落盘、不上云': 'faster-whisper · audio never saved or uploaded',
    '转写完成，换一段再试试': 'Done — record another one to try again',
    '结果来自本机 faster-whisper 真实转写 · 音频不落盘、不上云': 'Real transcription from local faster-whisper · audio never saved or uploaded',
    '开始录音': 'Start recording',
    '停止并转写': 'Stop & transcribe',
    '正在转写': 'Transcribing',
    '没有麦克风，或手边有音频文件？': 'No mic, or have an audio file handy?',
    '选一个音频文件转写': 'Pick an audio file to transcribe',
    '转写结果': 'Transcript',
    '复制': 'Copy',
    '已复制': 'Copied',
    '这是独立预览文件': 'This is a standalone preview file',
    '录音和转写要调用本机服务。点下面的按钮，在服务页面里打开这个预览（同一份文件、同一份代码，无需改动任何源码）就能直接试用。':
      'Recording and transcription call the local service. Open this preview from the service page below — same file, same code, no source changes — and try it right away.',
    '打开可试用版预览 →': 'Open the try-out preview →',
"""
js = must_replace(js, old_k, new_k, "i18n new keys")

open(os.path.join(OUT, "welcome-i18n.try.js"), "w", encoding="utf-8").write(js)
print("staged welcome-i18n.try.js:", len(js))

# ---------------------------------------------------------------------------
# 7) 预览：内联字典
# ---------------------------------------------------------------------------
tag = '<script src="/welcome-i18n.js"></script>'
assert html.count(tag) == 1, "welcome-i18n script tag not found"
preview = html.replace(tag, "<script>\n" + js + "\n</script>")
os.makedirs(os.path.dirname(PREVIEW), exist_ok=True)
open(PREVIEW, "w", encoding="utf-8").write(preview)
print("preview:", PREVIEW, f"{len(preview):,} chars")
os.makedirs(os.path.dirname(DIST_PREVIEW), exist_ok=True)
# 服务端托管的预览也内联新字典：dist 里的 welcome-i18n.js 还是旧版，不内联的话英文模式缺新词条
open(DIST_PREVIEW, "w", encoding="utf-8").write(preview)
print("dist preview:", DIST_PREVIEW)