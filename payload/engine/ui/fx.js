/* Lumen FX: yerel imleç korunur; yalnızca arayüzde hafif, akıcı hareketler vardır. */
(function () {
  var mx = innerWidth / 2, my = innerHeight / 2, raf = 0;
  addEventListener('mousemove', function (e) { mx = e.clientX; my = e.clientY; }, { passive: true });
  addEventListener('mousedown', function (e) {
    var target = e.target && e.target.closest ? e.target.closest('button,.btn') : null;
    if (!target) return;
    var r = document.createElement('div');
    r.className = 'ripple'; r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px';
    document.body.appendChild(r); setTimeout(function () { r.remove(); }, 850);
  });
  function loop() {
    var els = document.querySelectorAll('.magnetic');
    for (var i = 0; i < els.length; i++) {
      var el = els[i], b = el.getBoundingClientRect();
      if (!b.width) continue;
      var dx = mx - (b.left + b.width / 2), dy = my - (b.top + b.height / 2);
      var near = Math.hypot(dx, dy) < Math.max(b.width, b.height) * .85;
      var tx = near ? dx * .065 : 0, ty = near ? dy * .075 : 0;
      el._mx = (el._mx || 0) + (tx - (el._mx || 0)) * .13;
      el._my = (el._my || 0) + (ty - (el._my || 0)) * .13;
      el.style.translate = el._mx.toFixed(2) + 'px ' + el._my.toFixed(2) + 'px';
    }
    raf = requestAnimationFrame(loop);
  }
  if (!raf) loop();
})();
