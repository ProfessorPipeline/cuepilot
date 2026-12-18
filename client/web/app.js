'use strict';
const get=id=>document.getElementById(id), notice=get('notice');
const state={presets:[],active:null,notes:[],settings:{},answer:'',partial:'',lines:[],history:[],answering:false};
let prompter,floating,channel;
const guard=fn=>async(...args)=>{try{return await fn(...args);}catch(e){get('error').textContent=e.message;}};
async function api(path,method='GET',body){const options={method};if(body!==undefined){options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(body);}const r=await fetch(path,options);if(!r.ok){let detail;try{detail=(await r.json()).detail;}catch{}throw Error(typeof detail==='string'?detail:`Request failed (${r.status})`);}return r.status===204?null:r.json();}
function el(tag,text,doc=document){const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;return n;}
function markdown(target,text){target.replaceChildren();let list=null;for(const line of text.split('\n')){const bullet=line.match(/^\s*(?:[-*+•]|\d+[.)])\s+(.*)/);let node;if(bullet){if(!list){list=el('ul',undefined,target.ownerDocument);target.append(list);}node=el('li',undefined,target.ownerDocument);list.append(node);}else{list=null;node=el(/^#{1,6}\s/.test(line)?'h3':'p',undefined,target.ownerDocument);target.append(node);}const value=bullet?bullet[1]:line.replace(/^#{1,6}\s/,'');for(const piece of value.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)){node.append(el(piece.startsWith('**')?'strong':piece.startsWith('`')?'code':'span',piece.startsWith('**')?piece.slice(2,-2):piece.startsWith('`')?piece.slice(1,-1):piece,target.ownerDocument));}}}
function view(name){get('setup').hidden=name!=='setup';get('live').hidden=name!=='live';document.querySelectorAll('nav [data-view]').forEach(b=>b.classList.toggle('selected',b.dataset.view===name));}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>view(b.dataset.view));document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>get(b.dataset.close).close());
function promptValue(){return get('prompt-mode').value==='custom'?get('prompt').value:`You are my interview copilot.\n\nRole: ${get('role').value.trim()||'Interview candidate'}\nTopic: ${get('topic').value.trim()||'General interview'}\nFocus: ${get('focus').value.trim()||'Clear, relevant answers with concrete examples.'}`;}
function previewPrompt(){const custom=get('prompt-mode').value==='custom';get('quick-fields').hidden=custom;get('custom-field').hidden=!custom;markdown(get('prompt-preview'),promptValue());}
['role','topic','focus','prompt','prompt-mode'].forEach(id=>get(id).addEventListener('input',previewPrompt));
function presetFields(p){get('preset-name').value=p?.name||'Untitled interview';get('role-tag').value=p?.role_tag||'';get('prompt-mode').value=p?.mode||'quick';get('prompt').value=p?.prompt||'';for(const key of ['role','topic','focus'])get(key).value=p?.settings?.[key]||'';previewPrompt();}
function presetOptions(){const select=get('presets');select.replaceChildren(el('option','Unsaved preset'));select.firstChild.value='';for(const p of state.presets.filter(p=>p.name.toLowerCase().includes(get('preset-search').value.toLowerCase()))){const o=el('option',p.name);o.value=p.id;select.append(o);}select.value=state.active||'';badge();}
function badge(){get('active-preset').textContent=state.presets.find(p=>p.id===state.active)?.name||'No active preset';get('notes-count').textContent=state.notes.filter(n=>n.enabled).length+' active notes';}
async function loadPresets(){const d=await api('/api/presets');state.presets=d.presets;state.active=d.active_preset_id;presetOptions();}
get('preset-search').oninput=presetOptions;get('presets').onchange=guard(async()=>{const id=get('presets').value;if(!id)return;presetFields(state.presets.find(p=>p.id===id));await api(`/api/presets/${encodeURIComponent(id)}/activate`,'POST');state.active=id;badge();});
get('new').onclick=()=>{get('presets').value='';presetFields(null);notice.textContent='New draft. Save to activate this preset.';};
async function savePreset(){const id=get('presets').value;const body={name:get('preset-name').value.trim(),role_tag:get('role-tag').value,mode:get('prompt-mode').value,prompt:promptValue(),settings:Object.fromEntries(['role','topic','focus'].map(k=>[k,get(k).value]))};if(!body.name)throw Error('Give your preset a name.');const p=await api('/api/presets'+(id?'/'+encodeURIComponent(id):''),id?'PUT':'POST',body);await api(`/api/presets/${encodeURIComponent(p.id)}/activate`,'POST');await loadPresets();notice.textContent='Preset saved and active.';}
get('save').onclick=guard(savePreset);
function manage(){get('manage-list').replaceChildren();for(const p of state.presets){const row=el('div');row.className='row';const name=el('input');name.value=p.name;name.setAttribute('aria-label','Preset name');row.append(name);for(const action of ['Rename','Duplicate','Delete']){const b=el('button',action);b.onclick=guard(async()=>{if(action==='Delete'){if(!confirm(`Delete preset “${p.name}”?`))return;await api('/api/presets/'+encodeURIComponent(p.id),'DELETE');}else{const {id,...body}=p;body.name=action==='Duplicate'?p.name+' copy':name.value.trim();await api('/api/presets'+(action==='Rename'?'/'+encodeURIComponent(id):''),action==='Rename'?'PUT':'POST',body);}await loadPresets();manage();});row.append(b);}get('manage-list').append(row);}}
get('manage').onclick=()=>{manage();get('manage-dialog').showModal();};
async function loadNotes(){state.notes=(await api('/api/notes')).notes;get('notes').replaceChildren();for(const n of state.notes){const row=el('div');row.className='note';const toggle=el('input');toggle.type='checkbox';toggle.checked=n.enabled;toggle.setAttribute('aria-label','Enable '+n.filename);toggle.onchange=guard(async()=>{try{await api('/api/notes/'+encodeURIComponent(n.filename),'PATCH',{enabled:toggle.checked});await loadNotes();}catch(e){toggle.checked=n.enabled;throw e;}});row.append(toggle,el('span',`${n.filename} · ${Math.ceil(n.size/1024)} KB · ${n.enabled?'On':'Off'}`));const preview=el('button','Preview');preview.onclick=guard(async()=>{const d=await api('/api/notes/'+encodeURIComponent(n.filename));get('preview-title').textContent=n.filename;get('note-preview').textContent=d.text??d.content??'Preview unavailable';get('preview-dialog').showModal();});const del=el('button','Delete');del.disabled=n.example;del.title=n.example?'Example document is protected':'';del.onclick=guard(async()=>{if(!confirm(`Delete ${n.filename}?`))return;await api('/api/notes/'+encodeURIComponent(n.filename),'DELETE');await loadNotes();});row.append(preview,del);get('notes').append(row);}badge();}
async function upload(files){for(const f of files){if(!/\.(md|txt)$/i.test(f.name)||f.size>512*1024)throw Error('Use .md or .txt files up to 512 KB.');await api('/api/notes/upload','POST',{filename:f.name,text:await f.text()});}await loadNotes();get('upload').value='';notice.textContent='Documents uploaded.';}
get('upload').onchange=guard(e=>upload(e.target.files));get('drop').ondragover=e=>{e.preventDefault();get('drop').classList.add('drag');};get('drop').ondragleave=()=>get('drop').classList.remove('drag');get('drop').ondrop=guard(e=>{e.preventDefault();get('drop').classList.remove('drag');return upload(e.dataTransfer.files);});
function applySettings(s){state.settings=s;get('answer-size').value=get('quick-size').value=s.answer_size||'balanced';get('answer-style').value=s.answer_style||'bullets';get('auto-answer').checked=!!s.auto_answer;get('rolling').value=s.rolling_transcript_lines||20;get('rolling-value').value=get('rolling').value;}
async function saveSettings(){applySettings(await api('/api/settings','PUT',{answer_size:get('answer-size').value,answer_style:get('answer-style').value,auto_answer:get('auto-answer').checked,rolling_transcript_lines:Number(get('rolling').value)}));}
['answer-size','answer-style','auto-answer','rolling'].forEach(id=>get(id).onchange=guard(saveSettings));get('rolling').oninput=()=>get('rolling-value').value=get('rolling').value;get('quick-size').onchange=guard(async()=>{get('answer-size').value=get('quick-size').value;await saveSettings();});
function reconnect(path,connection,receive,active=()=>true,fatal=()=>{}){let socket,timer,stopped=false,attempt=0;function open(){if(stopped||!active())return;connection('connecting');socket=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+path);socket.onopen=()=>{attempt=0;connection('open');};socket.onmessage=e=>{if(!stopped&&active())receive(e.data);};socket.onerror=()=>socket.close();socket.onclose=e=>{if(stopped||!active())return;if(e.code===1008||e.code===1011||attempt>=5){connection('failed');fatal(e.code);return;}connection('retry');timer=setTimeout(open,Math.min(1000*2**attempt++,15000));};}open();return{send(data,limit=Infinity){if(socket?.readyState!==WebSocket.OPEN||socket.bufferedAmount>=limit)return false;socket.send(data);return true;},close(){stopped=true;clearTimeout(timer);socket?.close();}};}
function send(type,extra={}){if(!prompter?.send(JSON.stringify({type,...extra}))){notice.textContent='Not connected. Please refresh to reconnect.';return false;}return true;}
function renderTranscript(){get('final-lines').replaceChildren();state.lines.forEach(text=>{const b=el('button',text);b.onclick=()=>send('question',{text});get('final-lines').append(b);});get('partial').textContent=state.partial;if(get('autoscroll').checked)get('transcript').scrollTop=get('transcript').scrollHeight;}
function renderAnswer(){markdown(get('answer'),state.answer||'Your next answer starts here.');get('stream-state').textContent=state.answering?'· streaming':'';get('copy').disabled=!state.answer;get('answer-now').disabled=state.answering;syncFloating();}
function renderHistory(){get('history').replaceChildren();state.history.forEach((text,i)=>{const b=el('button',`${i+1} · ${text.slice(0,40)}`);b.title=text.slice(0,150);b.onclick=()=>{if(state.answering)return;state.answer=text;renderAnswer();};get('history').append(b);});}
function receive(data){let m;try{m=JSON.parse(data);}catch{return;}switch(m.type){case'transcript':if(m.final){state.lines.push(m.text);state.lines=state.lines.slice(-250);state.partial='';}else state.partial=m.text;renderTranscript();break;case'answer_start':state.answer='';state.answering=true;renderAnswer();break;case'answer_delta':state.answer+=m.text||'';renderAnswer();break;case'answer_end':state.answering=false;state.history.push(state.answer);state.history=state.history.slice(-12);renderHistory();renderAnswer();break;case'cleared':state.lines=[];state.partial='';state.answer='';renderTranscript();renderAnswer();break;case'notes_reloaded':notice.textContent=`${m.count} enabled notes reloaded.`;guard(loadNotes)();break;case'settings_changed':state.active=m.active_preset_id;if(m.settings)applySettings(m.settings);badge();break;case'error':state.answering=false;get('error').textContent=m.message||'Server error';renderAnswer();}syncFloating();}
get('answer-now').onclick=()=>send('answer_now');get('reload').onclick=()=>send('reload_notes');get('clear').onclick=()=>send('clear');get('question-form').onsubmit=e=>{e.preventDefault();const text=get('question').value.trim();if(text&&send('question',{text}))get('question').value='';};async function copy(){try{await navigator.clipboard.writeText(state.answer);notice.textContent='Answer copied.';}catch{notice.textContent='Clipboard unavailable. Select the answer to copy it.';}}get('copy').onclick=copy;
function snapshot(){return{type:'state',answer:state.answer,partial:state.partial,lines:state.lines.slice(-2),capture:get('capture-state').textContent,connection:get('connection').textContent,answering:state.answering};}
function syncFloating(){if(!floating||floating.window.closed)return;const s=snapshot();if(floating.channel)channel.postMessage(s);else floating.render(s);}
function hud(win,dispatch){const d=win.document;d.title='CuePilot · Floating Interview';d.documentElement.lang='en';const panel=el('div',undefined,d);panel.className='hud';const top=el('div',undefined,d);top.className='row between';top.append(el('strong','CuePilot',d));const dock=el('button','Dock Back',d);dock.onclick=()=>{win.close();view('live');window.focus();};top.append(dock);const status=el('p','',d);status.className='muted';const details=el('details',undefined,d);details.open=true;details.append(el('summary','Live transcript',d));const ticker=el('div','',d);ticker.className='ticker';details.append(ticker);const answer=el('div','',d);answer.className='answer markdown';const buttons=el('div',undefined,d);buttons.className='row';let font=24;for(const [label,action]of [['Answer Now',()=>dispatch('answer_now')],['Copy',copy],['Font −',()=>answer.style.fontSize=(font=Math.max(14,font-2))+'px'],['Font +',()=>answer.style.fontSize=(font=Math.min(48,font+2))+'px'],['Capture',()=>dispatch('capture')]]){const b=el('button',label,d);b.onclick=action;if(label==='Answer Now')b.className='primary';buttons.append(b);}const form=el('form',undefined,d);form.className='row';const input=el('input',undefined,d);input.placeholder='Quick ask…';input.setAttribute('aria-label','Quick question');const submit=el('button','Send',d);form.append(input,submit);form.onsubmit=e=>{e.preventDefault();if(input.value.trim()){dispatch('question',{text:input.value.trim()});input.value='';}};panel.append(top,status,details,answer,buttons,form);d.body.replaceChildren(panel);return s=>{status.textContent=s.connection+' · '+s.capture+(s.answering?' · streaming':'');ticker.textContent=[...s.lines,s.partial].filter(Boolean).join(' ');markdown(answer,s.answer||'Answers appear here.');};}
async function floatWindow(){
  let win;
  try{
    if(floating&&!floating.window.closed){floating.window.focus();return true;}
    let pip=false;
    if(window.documentPictureInPicture?.requestWindow){
      try{win=await window.documentPictureInPicture.requestWindow({width:440,height:580});pip=!!win;}
      catch(e){get('error').textContent='Always-on-top window unavailable: '+(e.message||String(e))+'. Trying a popup instead.';}
    }
    if(!win){
      notice.textContent='Tip: http://localhost:8000 in Chrome/Edge enables always-on-top.';
      try{win=window.open('','cuepilot-float','popup,width=440,height=580');}
      catch(e){throw Error('Allow popups for this site to open the floating window. '+(e.message||String(e)));}
      if(!win)throw Error('Allow popups for this site to open the floating window.');
    }
    for(const sheet of document.styleSheets){try{const style=win.document.createElement('style');style.textContent=Array.from(sheet.cssRules,r=>r.cssText).join('\n');win.document.head.append(style);}catch{}}
    const dispatch=(type,extra={})=>type==='capture'?get('mic').click():send(type,extra);
    const render=hud(win,pip?dispatch:(type,extra)=>floating.popupChannel.postMessage({type:'command',command:type,extra}));
    floating={window:win,render,channel:!pip};
    if(!pip){
      if(typeof BroadcastChannel!=='function'||typeof win.BroadcastChannel!=='function')throw Error('This browser needs BroadcastChannel support for the floating window.');
      channel=new BroadcastChannel('cuepilot-'+floatId);
      floating.popupChannel=new win.BroadcastChannel('cuepilot-'+floatId);
      floating.popupChannel.onmessage=e=>{if(e.data.type==='state')render(e.data);};
      channel.onmessage=e=>{if(e.data.type==='command')dispatch(e.data.command,e.data.extra);};
    }
    win.addEventListener('pagehide',()=>{if(floating?.window===win){floating.popupChannel?.close();channel?.close();floating=null;view('live');renderAnswer();}},{once:true});
    syncFloating();
    return true;
  }catch(e){
    if(floating?.window===win){floating.popupChannel?.close();channel?.close();channel=null;floating=null;}
    win?.close();
    get('error').textContent='Could not open the floating window: '+(e.message||String(e));
    return false;
  }
}
const floatId=Date.now().toString(36)+Math.random().toString(36).slice(2);document.querySelectorAll('[data-float]').forEach(b=>b.onclick=floatWindow);

    const micButton = get('mic'), micStatus = get('mic-status');
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    let micSession;
    function frameEncoder(inputRate, sendFrame) {
      const outputRate = 16000, interval = inputRate / outputRate;
      let frame = new DataView(new ArrayBuffer(640)), index = 0, filled = 0, sum = 0;
      return samples => {
        for (const sample of samples) {
          let remaining = 1;
          while (remaining > 1e-8) {
            const portion = Math.min(remaining, interval - filled);
            sum += sample * portion;
            filled += portion;
            remaining -= portion;
            if (filled >= interval - 1e-8) {
              const value = Math.max(-1, Math.min(1, sum / interval));
              frame.setInt16(index * 2, Math.round(value * (value < 0 ? 32768 : 32767)), true);
              sum = filled = 0;
              if (++index === 320) {
                sendFrame(frame.buffer);
                frame = new DataView(new ArrayBuffer(640));
                index = 0;
              }
            }
          }
        }
      };
    }

    async function processor(context, encode) {
      if (context.audioWorklet && window.AudioWorkletNode) {
        const source = `
          class CuePilotCapture extends AudioWorkletProcessor {
            process(inputs) {
              const mono = inputs[0] && inputs[0][0];
              if (mono) this.port.postMessage(mono);
              return true;
            }
          }
          registerProcessor('cuepilot-capture', CuePilotCapture);
        `;
        const url = URL.createObjectURL(new Blob([source], { type: 'text/javascript' }));
        try {
          await context.audioWorklet.addModule(url);
          const node = new AudioWorkletNode(context, 'cuepilot-capture', {
            channelCount: 1, channelCountMode: 'explicit', numberOfInputs: 1,
            numberOfOutputs: 1, outputChannelCount: [1]
          });
          node.port.onmessage = event => encode(event.data);
          return node;
        } catch (error) {
          if (!context.createScriptProcessor) throw error;
        } finally {
          URL.revokeObjectURL(url);
        }
      }
      const node = context.createScriptProcessor(1024, 1, 1);
      node.onaudioprocess = event => encode(event.inputBuffer.getChannelData(0));
      return node;
    }

    const sourceSelect = get('source'), echoToggle = get('echo');
    const captureState = get('capture-state');
    const stopTracks = stream => stream.getTracks().forEach(track => track.stop());
    function setCaptureState(label, live = false) {
      captureState.textContent = label;
      captureState.classList.toggle('live', live);
      syncFloating();
    }

    function stopCapture(message = 'Capture stopped.', error = false) {
      const session = micSession;
      micSession = null;
      if (session) {
        cancelAnimationFrame(session.animation);
        session.audio?.close();
        for (const stream of session.streams) stopTracks(stream);
        for (const node of session.nodes) node.disconnect();
        if (session.node?.port) {
          session.node.port.onmessage = null;
          session.node.port.close();
        } else if (session.node) session.node.onaudioprocess = null;
        if (session.context?.state !== 'closed') session.context?.close().catch(() => {});
      }
      get('live-level').value = get('mic-level').value = get('system-level').value = 0;
      get('test-audio').textContent = 'Test audio';
      micButton.textContent = 'Start capture';
      sourceSelect.disabled = false;
      echoToggle.disabled = sourceSelect.value === 'system';
      setCaptureState('Capture off');
      micStatus.textContent = error ? '' : message;
      get('audio-error').textContent = error ? message : '';
    }

    function trackStream(session, stream, kind) {
      if (micSession !== session) { stopTracks(stream); return false; }
      session.streams.push(stream);
      for (const track of stream.getAudioTracks()) {
        track.addEventListener('ended', () => {
          if (micSession === session) stopCapture(kind === 'system' ? 'System/tab audio sharing ended.' : 'Microphone access ended.');
        }, { once: true });
      }
      return true;
    }

    async function startCapture(preflight = false) {
      const mode = sourceSelect.value;
      const wantsSystem = mode !== 'mic', wantsMic = mode !== 'system';
      const devices = navigator.mediaDevices;
      const echoCancellation = echoToggle.checked;
      const session = { streams: [], nodes: [] };
      micSession = session;
      sourceSelect.disabled = echoToggle.disabled = true;
      micButton.textContent = 'Cancel capture';
      get('audio-error').textContent = '';
      setCaptureState('Starting capture');
      let requesting = 'audio';
      try {
        if (!window.isSecureContext) throw new Error('Open the localhost address from your SSH tunnel, or use trusted HTTPS.');
        if (!AudioContextClass) throw new Error('Web Audio is unavailable in this browser.');
        if (wantsSystem && !devices?.getDisplayMedia) throw new Error('System/tab audio sharing is unavailable in this browser.');
        if (wantsMic && !devices?.getUserMedia) throw new Error('Microphone capture is unavailable in this browser.');
        session.context = new AudioContextClass();
        const running = session.context.resume();
        running.catch(() => {});
        const sources = [];
        if (wantsSystem) {
          requesting = 'system/tab audio';
          micStatus.textContent = 'Waiting for screen or tab sharing…';
          const stream = await devices.getDisplayMedia({ video: true, audio: { echoCancellation: false, noiseSuppression: false } });
          stream.getVideoTracks().forEach(track => { track.stop(); stream.removeTrack(track); });
          if (!trackStream(session, stream, 'system')) return;
          if (!stream.getAudioTracks().some(track => track.readyState === 'live')) {
            throw new Error('No audio was shared. Choose a tab playing audio and enable “Share tab audio”, or enable “Share system audio” if offered.');
          }
          sources.push(['system', stream]);
        }
        if (wantsMic) {
          requesting = 'microphone';
          micStatus.textContent = 'Waiting for microphone permission…';
          const stream = await devices.getUserMedia({ audio: { channelCount: 1, echoCancellation }, video: false });
          if (!trackStream(session, stream, 'mic')) return;
          if (!stream.getAudioTracks().some(track => track.readyState === 'live')) throw new Error('No live microphone track was returned.');
          sources.push(['mic', stream]);
        }
        await running;
        if (micSession !== session) return;
        requesting = 'audio';
        const context = session.context;
        const encode = frameEncoder(context.sampleRate, frame => {
          if (micSession === session) session.audio?.send(frame, 32000);
        });
        const node = await processor(context, encode);
        if (micSession !== session) { node.port?.close(); node.disconnect(); return; }
        session.node = node;
        session.nodes.push(node);
        const mute = context.createGain();
        mute.gain.value = 0;
        session.nodes.push(mute);
        node.connect(mute).connect(context.destination);
        const meters = sources.map(([kind, stream]) => {
          const input = context.createMediaStreamSource(stream);
          const analyser = context.createAnalyser();
          const gain = context.createGain();
          analyser.fftSize = 512;
          gain.gain.value = 1 / sources.length;
          session.nodes.push(input, analyser, gain);
          input.connect(analyser).connect(gain).connect(node);
          return { analyser, samples: new Float32Array(analyser.fftSize), meter: get(kind + '-level') };
        });
        function updateMeters() {
          for (const { analyser, samples, meter } of meters) {
            analyser.getFloatTimeDomainData(samples);
            const rms = Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length);
            meter.value = Math.min(1, rms * 3);
          }
          get('live-level').value = Math.max(get('mic-level').value, get('system-level').value);
          session.animation = requestAnimationFrame(updateMeters);
        }
        updateMeters();
        if (!preflight) session.audio = reconnect('/ws/audio?source=' + encodeURIComponent(mode), state => {
          setCaptureState(state === 'open' ? 'Capture live' : state === 'retry' ? 'Audio reconnecting' : 'Connecting audio', state === 'open');
          micStatus.textContent = state === 'open' ? sourceSelect.selectedOptions[0].textContent + ' live.' :
            state === 'retry' ? 'Audio connection lost. Retrying…' : 'Connecting to speech recognition…';
        }, data => {
          let message;
          try { message = JSON.parse(data); } catch { return; }
          if (message?.type === 'status') micStatus.textContent = 'Audio connected · ' + message.source;
          if (message?.type === 'error') stopCapture(typeof message.message === 'string' ? message.message : 'Audio server error.', true);
        }, () => micSession === session, code => stopCapture('Audio stopped (' + code + '). Check audio configuration, then start again.', true));
        if (preflight) { setCaptureState('Audio test · not transmitting'); micStatus.textContent = 'Pre-flight only: audio stays in this browser.'; }
        micButton.textContent = 'Stop capture';
      } catch (error) {
        if (micSession !== session) return;
        stopCapture(error.name === 'NotAllowedError' ? 'Permission for ' + requesting + ' was denied or canceled.' :
          'Could not start ' + requesting + ': ' + error.message, true);
      }
    }

    micButton.onclick = () => micSession ? stopCapture() : startCapture();
    sourceSelect.onchange = () => { echoToggle.disabled = sourceSelect.value === 'system'; };
get('test-audio').onclick=()=>{if(micSession){stopCapture();return;}get('test-audio').textContent='Stop test';startCapture(true);};
async function launch(){await savePreset();await saveSettings();if(micSession)stopCapture();view('live');await startCapture();}
get('start').onclick=guard(launch);get('start-float').onclick=guard(async()=>{
  const opened=await floatWindow();
  if(!opened)get('error').textContent+=' Starting the interview in this tab instead.';
  const floatNotice=notice.textContent;
  await launch();
  if(floatNotice.startsWith('Tip:'))notice.textContent=floatNotice;
});
document.addEventListener('keydown',e=>{if(e.repeat||e.ctrlKey||e.altKey||e.metaKey||e.target.closest?.('input,textarea,select,button,a,[contenteditable]')||document.querySelector('dialog[open]'))return;const key=e.key.toLowerCase();if(e.code==='Space'){e.preventDefault();get('mic').click();}else if(key==='a'){e.preventDefault();get('answer-now').click();}else if(key==='f'){e.preventDefault();floatWindow();}else if(key==='r'){e.preventDefault();get('reload').click();}});
window.addEventListener('pagehide',()=>{stopCapture();prompter?.close();floating?.window.close();});
previewPrompt();
prompter=reconnect('/ws/prompter',status=>{get('connection').textContent=status==='open'?'Connected':status==='failed'?'Disconnected · refresh to retry':status==='retry'?'Reconnecting…':'Connecting…';get('connection').classList.toggle('live',status==='open');if(status==='open'){prompter.send(JSON.stringify({type:'auto_subscribe'}));}else if(state.answering){state.answering=false;notice.textContent='Answer interrupted. Reconnect and try again.';renderAnswer();}syncFloating();},receive);
(async()=>{const results=await Promise.allSettled([loadPresets().then(()=>presetFields(state.presets.find(p=>p.id===state.active))),loadNotes(),api('/api/settings').then(applySettings)]);const failures=results.filter(r=>r.status==='rejected');if(failures.length)get('error').textContent=failures.map(r=>r.reason.message).join(' · ');})();
