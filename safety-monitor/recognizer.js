(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.FlyffRecognition = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  function checkImage(image) {
    if (!image || !Number.isInteger(image.width) || !Number.isInteger(image.height) ||
        image.width < 1 || image.height < 1 || image.width * image.height > 16000000 ||
        !image.data || image.data.length !== image.width * image.height * 4) {
      throw new Error('图片无效或超过 1600 万像素');
    }
  }
  function gray(image) {
    checkImage(image);
    const pixels = new Uint8Array(image.width * image.height);
    let sum = 0, sum2 = 0;
    for (let i = 0; i < pixels.length; i++) {
      const j = i * 4;
      if (image.data[j + 3] !== 255) throw new Error('请使用不带透明区域的截图');
      const value = Math.round(image.data[j] * .299 + image.data[j + 1] * .587 + image.data[j + 2] * .114);
      pixels[i] = value; sum += value; sum2 += value * value;
    }
    const mean = sum / pixels.length;
    return { width: image.width, height: image.height, pixels, mean,
      deviation: Math.sqrt(Math.max(0, sum2 / pixels.length - mean * mean)) };
  }
  function createTemplate(image, metadata = {}) {
    const template = gray(image);
    if (template.width < 8 || template.height < 8 || template.width * template.height > 2000000)
      throw new Error('模板需至少 8×8，且不超过 200 万像素；请裁出弹窗的固定特征区域');
    let edgeSum = 0, edges = 0;
    for (let y = 0; y < template.height; y += 2) {
      for (let x = 0; x < template.width - 1; x += 2) {
        const i = y * template.width + x;
        edgeSum += Math.abs(template.pixels[i] - template.pixels[i + 1]); edges++;
      }
    }
    template.edgeMean = edgeSum / Math.max(1, edges);
    template.lowInformation = template.deviation < 12 || template.edgeMean < 1;
    template.testOnly = metadata.testOnly !== false || template.lowInformation;
    template.name = String(metadata.name || '未命名模板').slice(0, 100);
    return template;
  }
  function detect(image, template, options = {}) {
    const frame = gray(image);
    if (!template || !template.pixels || template.pixels.length !== template.width * template.height)
      throw new Error('请先建立模板');
    const threshold = options.threshold ?? .96;
    if (!Number.isFinite(threshold) || threshold < .5 || threshold > 1) throw new Error('阈值需在 0.5～1 之间');
    const scales = options.scales || [1];
    if (!Array.isArray(scales) || !scales.length || scales.length > 5 || scales.some(s => !Number.isFinite(s) || s < .5 || s > 2))
      throw new Error('缩放比例需为 0.5～2，最多 5 个');
    const roi = options.roi || { x: 0, y: 0, width: frame.width, height: frame.height };
    if (Object.values(roi).length !== 4 || ['x','y','width','height'].some(k => !Number.isInteger(roi[k])) ||
        roi.x < 0 || roi.y < 0 || roi.width < 1 || roi.height < 1 || roi.x + roi.width > frame.width || roi.y + roi.height > frame.height)
      throw new Error('检测区域超出截图范围');
    const stride = options.stride ?? 6;
    if (!Number.isInteger(stride) || stride < 1 || stride > 32) throw new Error('搜索步长无效');
    const probes = [];
    for (let y = 0; y < 16; y++) for (let x = 0; x < 20; x++) {
      const tx = Math.round(x * (template.width - 1) / 19);
      const ty = Math.round(y * (template.height - 1) / 15);
      probes.push([tx / (template.width - 1), ty / (template.height - 1), template.pixels[ty * template.width + tx]]);
    }
    let best = { score: -1, box: null }, evaluations = 0, truncated = false;
    const limit = 100000;
    const scoreAt = (x,y,w,h) => {
      if (++evaluations > limit) { truncated = true; return -1; }
      let error = 0;
      for (const [px,py,value] of probes)
        error += Math.abs(frame.pixels[(y + Math.round(py * (h - 1))) * frame.width + x + Math.round(px * (w - 1))] - value);
      return 1 - error / (255 * probes.length);
    };
    for (const scale of scales) {
      const w = Math.max(8, Math.round(template.width * scale)), h = Math.max(8, Math.round(template.height * scale));
      const xmax = roi.x + roi.width - w, ymax = roi.y + roi.height - h;
      if (xmax < roi.x || ymax < roi.y) continue;
      const candidates = [];
      for (let y = roi.y; y <= ymax && !truncated; y += stride) {
        for (let x = roi.x; x <= xmax && !truncated; x += stride) {
          const score = scoreAt(x,y,w,h);
          candidates.push({ score, x, y });
          candidates.sort((a,b) => b.score - a.score);
          if (candidates.length > 8) candidates.pop();
        }
      }
      for (const candidate of candidates) {
        for (let y = Math.max(roi.y,candidate.y-stride); y <= Math.min(ymax,candidate.y+stride) && !truncated; y++) {
          for (let x = Math.max(roi.x,candidate.x-stride); x <= Math.min(xmax,candidate.x+stride) && !truncated; x++) {
            const score = scoreAt(x,y,w,h);
            if (score > best.score) best = { score, box: { x, y, width:w, height:h }, scale };
          }
        }
      }
    }
    // Verify every template pixel at the best coarse location; sparse probes alone
    // can give false positives on repeated patterns.
    if (best.box) {
      let error = 0;
      const b = best.box;
      for (let y=0; y<template.height; y++) for (let x=0; x<template.width; x++) {
        const fx = b.x + Math.round(x * (b.width-1)/(template.width-1));
        const fy = b.y + Math.round(y * (b.height-1)/(template.height-1));
        error += Math.abs(template.pixels[y*template.width+x] - frame.pixels[fy*frame.width+fx]);
      }
      best.score = 1-error/(255*template.pixels.length);
    }
    const uniformFrame = !template.lowInformation && frame.deviation < 3;
    const valid = !truncated && !!best.box && !uniformFrame;
    return { schemaVersion:1, matched:valid && best.score >= threshold, score:Math.max(0,best.score),
      threshold, box:best.box, scale:best.scale ?? null, valid,
      reason:truncated?'search-budget-exceeded':!best.box?'template-larger-than-region':uniformFrame?'uniform-capture':'ok',
      testOnly:template.testOnly, lowInformation:template.lowInformation,
      source:'provided-image', automaticActionsSupported:false, evaluations };
  }
  class PresenceTracker {
    constructor({ confirmFrames=3, clearFrames=2, persistentMs=30000, maxGapMs=3000, onEvent=()=>{} }={}) {
      if (![confirmFrames,clearFrames].every(n=>Number.isInteger(n)&&n>0) || ![persistentMs,maxGapMs].every(n=>Number.isFinite(n)&&n>0))
        throw new Error('持续检测参数无效');
      Object.assign(this,{confirmFrames,clearFrames,persistentMs,maxGapMs,onEvent}); this.reset();
    }
    reset() { this.hits=0;this.misses=0;this.since=null;this.last=null;this.confirmed=false;this.persistent=false; }
    observe(result, now) {
      if (!Number.isFinite(now) || (this.last!==null && now<this.last)) throw new Error('检测时钟必须单调递增');
      if (this.last!==null && now-this.last>this.maxGapMs) this.reset();
      this.last=now;
      const emit=type=>this.onEvent({type,atMs:now,testOnly:true,automaticActionsSupported:false});
      if (!result || !result.valid) { this.reset();emit('capture-invalid');return; }
      if (!result.matched) {
        this.hits=0; this.since=null; this.persistent=false; this.misses++;
        if (this.misses>=this.clearFrames && this.confirmed) {this.confirmed=false;emit('match-cleared');}
        return;
      }
      this.misses=0;this.hits++;
      if (this.since===null) this.since=now;
      if (!this.confirmed && this.hits>=this.confirmFrames) {this.confirmed=true;emit('match-confirmed');}
      if (this.confirmed && !this.persistent && now-this.since>=this.persistentMs) {
        this.persistent=true;emit('match-persistent');
      }
    }
  }
  return { createTemplate, detect, PresenceTracker, version:'0.1.0', automaticActionsSupported:false };
});
