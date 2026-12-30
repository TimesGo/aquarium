/* 帧率：主栏上一块小面板，选上限、开关左上角的读数。节拍本身在 pace.js */
import { CAPS, createCounter } from './pace.js';
import { enter, slide } from './light/panel.js';

const el = (tag, cls, text) => { const e = document.createElement(tag); if(cls) e.className = cls; if(text) e.textContent = text; return e; };

/** @param {{ data:{ cap:number, fps:boolean }, onSave:()=>void, onClose:()=>void }} o */
export function createSpeed({ data, onSave, onClose }){
  const root = el('aside','light speed'), read = el('div','fps'), count = createCounter(); root.hidden = true; root.setAttribute('aria-label','帧率'); read.setAttribute('aria-hidden','true');
  const button = (to, text, fn, title='') => { const b = /** @type {HTMLButtonElement} */ (el('button','',text)); b.type = 'button'; if(title) b.title = title; b.addEventListener('click', fn); to.append(b); return b; };
  const head = el('header'); head.append(el('strong','','帧率')); const shut = button(head, '×', ()=>onClose(), '收起'); shut.className = 'shut'; shut.setAttribute('aria-label','收起帧率面板'); root.append(head);
  const seg = el('div','seg pills'); seg.style.setProperty('--n', String(CAPS.length)); seg.setAttribute('role','group'); seg.setAttribute('aria-label','帧率上限'); root.append(seg);
  const picks = CAPS.map(cap=>button(seg, cap ? `${cap} 帧` : '跟随显示器', ()=>{ data.cap = cap; onSave(); sync(); }, cap ? `每秒最多 ${cap} 帧，显卡更省电、更凉` : '显示器刷新多快就画多快'));
  const line = el('h2','','显示帧率'), show = button(line, '', ()=>{ data.fps = !data.fps; onSave(); sync(); }, '在左上角显示实际帧率'); show.className = 'toggle'; show.setAttribute('aria-label','显示帧率'); root.append(line);
  for(const e of ['pointerdown','wheel','keydown']) root.addEventListener(e, v=>v.stopPropagation()); root.addEventListener('keydown', e=>{ if(e.key==='Escape') onClose(); });
  function sync(){ const at = CAPS.indexOf(data.cap); picks.forEach((b,i)=>b.setAttribute('aria-pressed', String(i===at))); slide(seg, at); show.setAttribute('aria-pressed', String(data.fps)); read.hidden = !data.fps; }
  sync();
  return {
    root, read, get open(){ return !root.hidden; }, get cap(){ return data.cap; },
    toggle(on=root.hidden){ if(on && root.hidden) enter(root); root.hidden = !on; },
    /** 画完一帧报一次 @param {number} now 毫秒 */
    tick(now){ const v = count(now); if(v!==null && data.fps) read.textContent = `${v} 帧`; },
  };
}
