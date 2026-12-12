/* Lumen Runtime: sahne çizimi + basit fizik. Editör önizlemesi ve dışa aktarılan oyun aynı kodu kullanır. */
var LumenRuntime = (function () {
  function hexA(h, a) {
    var m = /^#?([0-9a-f]{6})$/i.exec(h || '');
    if (!m) return 'rgba(255,255,255,' + a + ')';
    var n = parseInt(m[1], 16);
    return 'rgba(' + (n >> 16) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
  }
  function rr(c, x, y, w, h, r) {
    c.beginPath();
    if (c.roundRect) c.roundRect(x, y, w, h, r); else c.rect(x, y, w, h);
  }
  function drawObject(c, o, opt) {
    var ed = opt && opt.editor;
    if (o.visible === false && !ed) return;
    c.save();
    c.translate(o.x, o.y);
    c.rotate((o.rot || 0) * Math.PI / 180);
    if (o.visible === false) c.globalAlpha = 0.3;
    if (o.type === 'box') {
      c.fillStyle = o.color; rr(c, -o.w / 2, -o.h / 2, o.w, o.h, Math.min(8, o.h / 3)); c.fill();
      c.strokeStyle = 'rgba(255,255,255,.18)'; c.lineWidth = 1; c.stroke();
    } else if (o.type === 'circle') {
      c.fillStyle = o.color; c.beginPath(); c.ellipse(0, 0, o.w / 2, o.h / 2, 0, 0, Math.PI * 2); c.fill();
      c.strokeStyle = 'rgba(255,255,255,.18)'; c.stroke();
    } else if (o.type === 'text') {
      c.fillStyle = o.color; c.font = '600 ' + Math.max(8, o.h * 0.7) + 'px "Segoe UI", sans-serif';
      c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(o.text || '', 0, 0);
    } else if (o.type === 'light') {
      var r = Math.max(8, o.w / 2), g = c.createRadialGradient(0, 0, 0, 0, 0, r);
      g.addColorStop(0, hexA(o.color, 0.5)); g.addColorStop(1, hexA(o.color, 0));
      c.globalCompositeOperation = 'lighter'; c.fillStyle = g; c.beginPath(); c.arc(0, 0, r, 0, Math.PI * 2); c.fill();
      c.globalCompositeOperation = 'source-over';
      if (ed) { c.fillStyle = o.color; c.beginPath(); c.arc(0, 0, 5, 0, Math.PI * 2); c.fill(); }
    } else if (o.type === 'camera' && ed) {
      c.strokeStyle = o.color; c.setLineDash([8, 6]); c.lineWidth = 1.5; c.strokeRect(-o.w / 2, -o.h / 2, o.w, o.h);
      c.setLineDash([]); c.fillStyle = o.color; c.font = '12px "Segoe UI"'; c.textAlign = 'left';
      c.fillText('Kamera', -o.w / 2 + 6, -o.h / 2 + 16);
    }
    c.restore();
  }

  function start(canvas, scene, opt) {
    opt = opt || {};
    var c = canvas.getContext('2d'), dpr = opt.dpr || 1;
    var objs = JSON.parse(JSON.stringify(scene.objects || []));
    objs.forEach(function (o) { o.vx = 0; o.vy = 0; o.on = false; o.ix = o.x; o.iy = o.y; });
    var solids = objs.filter(function (o) { return (o.type === 'box' || o.type === 'circle') && o.physics === 'static' && o.visible !== false; });
    var keys = {};
    function kd(e) { keys[e.code] = true; if (/^(Space|Arrow)/.test(e.code)) e.preventDefault(); }
    function ku(e) { keys[e.code] = false; }
    window.addEventListener('keydown', kd); window.addEventListener('keyup', ku);
    var cam = objs.filter(function (o) { return o.type === 'camera'; })[0];
    var hero = objs.filter(function (o) { return o.controllable; })[0];
    var cx = cam ? cam.x : 0, cy = cam ? cam.y : 0, last = performance.now(), raf = 0, run = true;

    function hit(o, xAxis) {
      for (var i = 0; i < solids.length; i++) {
        var s = solids[i]; if (s === o) continue;
        var dx = o.x - s.x, dy = o.y - s.y, px = (o.w + s.w) / 2 - Math.abs(dx), py = (o.h + s.h) / 2 - Math.abs(dy);
        if (px > 0 && py > 0) {
          if (xAxis) { o.x += dx > 0 ? px : -px; o.vx = 0; }
          else { if (dy < 0) { o.y -= py; o.on = true; } else o.y += py; o.vy = 0; }
        }
      }
    }
    function step(dt) {
      objs.forEach(function (o) {
        if (o.physics !== 'dynamic' || o.visible === false) return;
        if (o.controllable) {
          var l = keys.ArrowLeft || keys.KeyA, r = keys.ArrowRight || keys.KeyD;
          o.vx = ((r ? 1 : 0) - (l ? 1 : 0)) * 320;
          if ((keys.ArrowUp || keys.KeyW || keys.Space) && o.on) { o.vy = -640; o.on = false; }
        }
        o.vy += 1500 * dt; o.x += o.vx * dt; hit(o, true);
        o.y += o.vy * dt; o.on = false; hit(o, false);
        if (o.y > 4000) { o.x = o.ix; o.y = o.iy; o.vy = 0; }
      });
    }
    function frame(now) {
      if (!run) return;
      var dt = Math.min(0.033, (now - last) / 1000); last = now; step(dt);
      var W = canvas.width / dpr, H = canvas.height / dpr;
      c.setTransform(dpr, 0, 0, dpr, 0, 0);
      var bg = c.createLinearGradient(0, 0, 0, H); bg.addColorStop(0, '#0e0e16'); bg.addColorStop(1, '#07070a');
      c.fillStyle = bg; c.fillRect(0, 0, W, H);
      var tx = hero ? hero.x : (cam ? cam.x : 0), ty = hero ? hero.y : (cam ? cam.y : 0);
      var k = Math.min(1, dt * 6); cx += (tx - cx) * k; cy += (ty - cy) * k;
      var z = cam ? Math.min(W / cam.w, H / cam.h) : 1;
      c.save(); c.translate(W / 2, H / 2); c.scale(z, z); c.translate(-cx, -cy);
      objs.forEach(function (o) { drawObject(c, o, {}); });
      c.restore();
      raf = requestAnimationFrame(frame);
    }
    raf = requestAnimationFrame(frame);
    return {
      stop: function () { run = false; cancelAnimationFrame(raf); window.removeEventListener('keydown', kd); window.removeEventListener('keyup', ku); }
    };
  }
  return { start: start, drawObject: drawObject, hexA: hexA };
})();
