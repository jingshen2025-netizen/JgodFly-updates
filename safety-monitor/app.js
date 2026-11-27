'use strict';
const $=id=>document.getElementById(id);
let template=null,frame=null,lastResult=null,loadGeneration=0;
function canvasData(canvas){return canvas.getContext('2d',{willReadFrequently:true}).getImageData(0,0,canvas.width,canvas.height);}
function render(canvas,data){canvas.width=data.width;canvas.height=data.height;canvas.getContext('2d').putImageData(data,0,0);}
async function decode(url){const img=new Image();img.src=url;await img.decode();if(img.width*img.height>16000000)throw new Error('图片超过 1600 万像素');const c=document.createElement('canvas');c.width=img.width;c.height=img.height;c.getContext('2d').drawImage(img,0,0);return canvasData(c);}
async function readFile(file){if(!file)throw new Error('未选择图片');if(file.size>20000000)throw new Error('图片文件超过 20 MB');const url=URL.createObjectURL(file);try{return await decode(url);}finally{URL.revokeObjectURL(url);}}
function invalidate(){lastResult=null;$('simulate').disabled=true;$('result').textContent='设置已改变，请重新检测。';}
function setTemplate(data,name){template=FlyffRecognition.createTemplate(data,{name,testOnly:true});render($('template-preview'),data);$('template-status').textContent=`${name} · ${data.width} × ${data.height} · ${template.lowInformation?'特征不足，强制仅测试':'已加载，尚未验证真实验证码'}`;invalidate();$('detect').disabled=!frame;}
function setFrame(data){frame=data;render($('frame-preview'),data);invalidate();$('detect').disabled=!template;}
function report(error){$('result').textContent='无法完成：'+error.message;lastResult=null;$('simulate').disabled=true;}
async function resetTemplate(){const generation=++loadGeneration;try{const data=await decode(FLYFF_PLACEHOLDER.dataUrl);if(generation===loadGeneration)setTemplate(data,'白图占位样本');}catch(e){report(e);}}
$('reset-template').onclick=resetTemplate;
$('template-file').onchange=async e=>{const generation=++loadGeneration;try{const file=e.target.files[0],data=await readFile(file);if(generation===loadGeneration)setTemplate(data,file.name);}catch(err){report(err);}};
let frameGeneration=0;
$('frame-file').onchange=async e=>{const generation=++frameGeneration;try{const data=await readFile(e.target.files[0]);if(generation===frameGeneration)setFrame(data);}catch(err){report(err);}};
function demo(positive){frameGeneration++;const c=document.createElement('canvas');c.width=800;c.height=450;const ctx=c.getContext('2d');ctx.fillStyle='#26334a';ctx.fillRect(0,0,c.width,c.height);if(positive){ctx.fillStyle='white';ctx.fillRect(210,150,369,148);}setFrame(canvasData(c));}
$('positive-demo').onclick=()=>demo(true);$('negative-demo').onclick=()=>demo(false);
$('threshold').oninput=invalidate;$('multiscale').onchange=invalidate;
$('detect').onclick=()=>{try{if(!frame||!template)return;const result=FlyffRecognition.detect(frame,template,{threshold:Number($('threshold').value),scales:$('multiscale').checked?[.85,1,1.15]:[1]});lastResult=result;render($('frame-preview'),frame);if(result.matched&&result.box){const ctx=$('frame-preview').getContext('2d'),b=result.box;ctx.strokeStyle='#ec5071';ctx.lineWidth=3;ctx.strokeRect(b.x,b.y,b.width,b.height);}const status=!result.valid?`检测无效：${result.reason}`:result.matched?'匹配到模板（不代表已识别验证码）':'未匹配到模板';$('result').textContent=`${status} · 相似度 ${(result.score*100).toFixed(1)}% · 仅测试，不会操作游戏`;$('simulate').disabled=!result.valid;}catch(e){report(e);}};
$('simulate').onclick=()=>{if(!lastResult)return;const events=[];const tracker=new FlyffRecognition.PresenceTracker({onEvent:e=>events.push(e)});for(let ms=0;ms<=30000;ms+=1000)tracker.observe(lastResult,ms);$('events').textContent=events.length?events.map(e=>JSON.stringify(e)).join('\n'):'没有匹配结果，不触发出现或持续存在事件。';};
$('clear-events').onclick=()=>{$('events').textContent='尚无事件';};
resetTemplate();
