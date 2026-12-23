/*
 * Tabuleiro de pastos para o coletor offline.
 *
 * A geometria é a mesma do /jogo: projeção equiretangular local, corrigida
 * pela latitude média e com 10% de margem. O módulo não depende de React, de
 * rede ou de bibliotecas, para poder ser usado pelo notebook no campo.
 */
(function () {
  'use strict';

  var NS = 'http://www.w3.org/2000/svg';
  var WIDTH = 1000;
  var COLORS = {
    grass: '#ADBF8B',
    grassLight: '#BFCF9E',
    meadowEdge: '#8FA96B',
    dirt: '#D9BC90',
    wood: '#8A6F4D',
    woodDark: '#6E5638',
    woodLight: '#B29A76',
    woodLightDark: '#95805D',
    ink: '#1C1917',
    occupied: ['#B5CD93', '#CDD69F', '#E0D49C', '#D9BC8E'],
    occupiedBase: ['#A4C17E', '#BDC983', '#D6C47E', '#C7A671'],
    resting: ['#D9BC8E', '#E0D49C', '#C6D9A6', '#A8C580'],
    restingBase: ['#C7A671', '#D6C47E', '#B7CE93', '#8FB265']
  };

  function el(tag, attrs, parent) {
    var node = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (key) {
      if (attrs[key] !== undefined && attrs[key] !== null) node.setAttribute(key, String(attrs[key]));
    });
    if (parent) parent.appendChild(node);
    return node;
  }

  function finitePoint(point) {
    return Array.isArray(point) && point.length > 1 && Number.isFinite(Number(point[0])) && Number.isFinite(Number(point[1]));
  }

  function allPoints(pastures, boundary) {
    var points = [];
    (Array.isArray(boundary) ? boundary : []).forEach(function (point) { if (finitePoint(point)) points.push(point); });
    (Array.isArray(pastures) ? pastures : []).forEach(function (pasture) {
      (Array.isArray(pasture.polygon) ? pasture.polygon : []).forEach(function (point) { if (finitePoint(point)) points.push(point); });
    });
    return points;
  }

  function projection(points) {
    var meanLat = points.reduce(function (sum, point) { return sum + Number(point[0]); }, 0) / points.length;
    var stretch = Math.cos(meanLat * Math.PI / 180);
    var planar = function (point) { return { x: Number(point[1]) * stretch, y: -Number(point[0]) }; };
    var projected = points.map(planar);
    var minX = Math.min.apply(Math, projected.map(function (p) { return p.x; }));
    var maxX = Math.max.apply(Math, projected.map(function (p) { return p.x; }));
    var minY = Math.min.apply(Math, projected.map(function (p) { return p.y; }));
    var maxY = Math.max.apply(Math, projected.map(function (p) { return p.y; }));
    var rawWidth = Math.max(maxX - minX, 1e-9);
    var rawHeight = Math.max(maxY - minY, 1e-9);
    var padding = Math.max(rawWidth, rawHeight) * 0.1;
    var scale = WIDTH / (rawWidth + padding * 2);
    return {
      width: WIDTH,
      height: (rawHeight + padding * 2) * scale,
      toLocal: function (point) {
        var p = planar(point);
        return { x: (p.x - minX + padding) * scale, y: (p.y - minY + padding) * scale };
      }
    };
  }

  function pathData(points) {
    if (!points.length) return '';
    return points.map(function (point, index) { return (index ? 'L' : 'M') + point.x.toFixed(2) + ',' + point.y.toFixed(2); }).join(' ') + ' Z';
  }

  function centroid(points) {
    if (!points.length) return { x: WIDTH / 2, y: 100 };
    var sum = points.reduce(function (acc, point) { acc.x += point.x; acc.y += point.y; return acc; }, { x: 0, y: 0 });
    return { x: sum.x / points.length, y: sum.y / points.length };
  }

  function spacedPoints(ring, spacing) {
    var result = [];
    for (var i = 0; i < ring.length; i += 1) {
      var a = ring[i];
      var b = ring[(i + 1) % ring.length];
      var distance = Math.hypot(b.x - a.x, b.y - a.y);
      var count = Math.max(1, Math.floor(distance / spacing));
      for (var j = 0; j < count; j += 1) result.push({ x: a.x + (b.x - a.x) * j / count, y: a.y + (b.y - a.y) * j / count });
    }
    return result;
  }

  function defs(parent) {
    var d = el('defs', {}, parent);
    var ground = el('linearGradient', { id: 'milk-board-ground', x1: 0, y1: 0, x2: 0.3, y2: 1 }, d);
    el('stop', { offset: 0, 'stop-color': COLORS.grassLight }, ground);
    el('stop', { offset: 1, 'stop-color': COLORS.grass }, ground);
    var grass = el('pattern', { id: 'milk-board-grass', width: 46, height: 46, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(8)' }, d);
    var strokes = el('g', { stroke: COLORS.meadowEdge, 'stroke-width': 1.6, 'stroke-linecap': 'round', opacity: 0.5 }, grass);
    ['M6 12 q1 -5 2 -7 M10 12 q0 -4 -1 -6', 'M30 34 q1 -5 2 -7 M34 34 q0 -4 -1 -6', 'M38 10 q1 -4 2 -6', 'M14 40 q1 -4 2 -6'].forEach(function (dValue) { el('path', { d: dValue, fill: 'none' }, strokes); });
    ['occupied', 'resting'].forEach(function (kind) {
      var stops = COLORS[kind];
      var bases = COLORS[kind + 'Base'];
      stops.forEach(function (light, index) {
        var gradient = el('linearGradient', { id: 'milk-board-' + kind + '-' + index, x1: 0, y1: 0, x2: 0.35, y2: 1 }, d);
        el('stop', { offset: 0, 'stop-color': light }, gradient);
        el('stop', { offset: 1, 'stop-color': bases[index] }, gradient);
      });
    });
  }

  function draw(svg, options) {
    options = options || {};
    if (!svg || typeof document === 'undefined') return;
    var pastures = Array.isArray(options.pastures) ? options.pastures : [];
    var boundary = Array.isArray(options.boundary) ? options.boundary : [];
    var points = allPoints(pastures, boundary);
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    if (!points.length) {
      svg.setAttribute('viewBox', '0 0 1000 600');
      svg.setAttribute('aria-label', 'Mapa de pastos sem geometria cadastrada');
      return;
    }
    var project = projection(points);
    const focus = allPoints(pastures, []).map(project.toLocal);
    if (!options.fullExtent && focus.length) {
      const xs = focus.map(point => point.x), ys = focus.map(point => point.y);
      const x = Math.min(...xs), y = Math.min(...ys);
      const w = Math.max(...xs) - x, h = Math.max(...ys) - y;
      const pad = Math.max(w, h) * .065;
      svg.setAttribute('viewBox', [x-pad, y-pad, w+2*pad, h+2*pad].join(' '));
    } else {
      svg.setAttribute('viewBox', '0 0 ' + project.width + ' ' + project.height.toFixed(2));
    }
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    svg.setAttribute('role', 'group');
    svg.setAttribute('aria-label', 'Mapa de pastos da fazenda');
    defs(svg);
    var boundaryProjected = boundary.map(project.toLocal);
    if (boundaryProjected.length) {
      var perimeter = pathData(boundaryProjected);
      el('path', { d: perimeter, fill: 'url(#milk-board-ground)', filter: 'drop-shadow(0 5px 5px rgba(28,25,23,.18))' }, svg);
      el('path', { d: perimeter, fill: 'url(#milk-board-grass)', 'pointer-events': 'none' }, svg);
      var fence = el('g', { 'aria-hidden': 'true', 'pointer-events': 'none' }, svg);
      el('path', { d: perimeter, fill: 'none', stroke: COLORS.dirt, 'stroke-width': 7, 'stroke-linejoin': 'round', opacity: 0.7 }, fence);
      el('path', { d: perimeter, fill: 'none', stroke: COLORS.wood, 'stroke-width': 1.7, 'stroke-linejoin': 'round', opacity: 0.9 }, fence);
      el('path', { d: perimeter, fill: 'none', stroke: COLORS.wood, 'stroke-width': 1.2, 'stroke-dasharray': '9 7', 'stroke-linejoin': 'round', opacity: 0.65 }, fence);
      spacedPoints(boundaryProjected, 34).forEach(function (post) { el('circle', { cx: post.x, cy: post.y, r: 3.1, fill: COLORS.wood }, fence); });
    }
    pastures.forEach(function (pasture, index) {
      var ring = (Array.isArray(pasture.polygon) ? pasture.polygon : []).filter(finitePoint).map(project.toLocal);
      if (ring.length < 3) return;
      var path = pathData(ring);
      var center = centroid(ring);
      var occupancy = options.occupancy && options.occupancy[pasture.id];
      var selected = String(options.selected || '') === String(pasture.id);
      var group = el('g', {
        'data-pasture-id': pasture.id,
        role: 'button',
        tabindex: 0,
        'aria-pressed': selected ? 'true' : 'false',
        'aria-label': 'Pasto ' + (pasture.name || pasture.id) + (occupancy && occupancy.label ? ', ' + occupancy.label : '') + (occupancy && occupancy.count != null ? ', ' + occupancy.count + ' vacas' : '')
      }, svg);
      group.style.cursor = 'pointer';
      group.addEventListener('click', function () { if (typeof options.onSelect === 'function') options.onSelect(pasture.id, pasture); });
      group.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); if (typeof options.onSelect === 'function') options.onSelect(pasture.id, pasture); }
      });
      var colorIndex = occupancy && Number.isFinite(Number(occupancy.days)) ? Math.min(3, Math.max(0, Math.floor(Number(occupancy.days) / 8))) : index % 4;
      el('path', { d: path, fill: 'url(#milk-board-' + (occupancy ? 'occupied' : 'resting') + '-' + colorIndex + ')', stroke: selected ? '#256D4B' : COLORS.meadowEdge, 'stroke-width': selected ? 3 : 1.4, 'stroke-linejoin': 'round' }, group);
      el('path', { d: path, fill: 'url(#milk-board-grass)', opacity: 0.65, 'pointer-events': 'none' }, group);
      var internalFence = el('g', { 'aria-hidden': 'true', 'pointer-events': 'none' }, group);
      el('path', { d: path, fill: 'none', stroke: selected ? '#6E5638' : COLORS.woodLight, 'stroke-width': selected ? 1.8 : 1.4, 'stroke-linejoin': 'round' }, internalFence);
      el('path', { d: path, fill: 'none', stroke: COLORS.woodLight, 'stroke-width': 1, 'stroke-dasharray': '8 6', 'stroke-linejoin': 'round', opacity: 0.7 }, internalFence);
      spacedPoints(ring, 28).forEach(function (post) { el('circle', { cx: post.x, cy: post.y, r: 2.2, fill: COLORS.woodLight }, internalFence); });
      var label = el('text', { x: center.x, y: center.y, 'text-anchor': 'middle', 'dominant-baseline': 'middle', fill: COLORS.ink, stroke: '#fff9eb', 'stroke-width': 5, 'paint-order': 'stroke', 'font-size': 29, 'font-weight': 700, 'font-family': 'Inter, system-ui, sans-serif', 'pointer-events': 'none' }, group);
      label.textContent = pasture.name || pasture.id || 'Pasto';
      if (occupancy && occupancy.count > 0) {
        for (var cow = 0; cow < Math.min(5, Math.max(2, occupancy.count)); cow++) {
          var marker = el('g', { transform: 'translate(' + (center.x - 35 + (cow % 3) * 32) + ' ' +
            (center.y + 30 + Math.floor(cow / 3) * 24) + ') rotate(' + (cow % 2 ? 22 : -18) + ')',
            'pointer-events': 'none', 'aria-hidden': 'true' }, group);
          el('ellipse', { rx: 8, ry: 12, fill: '#fff9eb', stroke: '#9a8663', 'stroke-width': 1.1 }, marker);
          el('ellipse', { cy: -11, rx: 5, ry: 4, fill: '#f6e9c9' }, marker);
          el('ellipse', { cx: -3, cy: -4, rx: 3, ry: 5, fill: '#4e4738' }, marker);
          el('ellipse', { cx: 4, cy: 4, rx: 3, ry: 4, fill: '#4e4738' }, marker);
        }
      }
      if (occupancy && (occupancy.label || occupancy.count != null)) {
        var badge = el('g', { transform: 'translate(' + (center.x + 35) + ' ' + (center.y - 28) + ')', 'pointer-events': 'none' }, group);
        el('rect', { x: -58, y: -13, width: 116, height: 26, rx: 13, fill: '#FFF9EF', stroke: COLORS.wood, 'stroke-width': 1.2 }, badge);
        var badgeText = el('text', { x: 0, y: 1, 'text-anchor': 'middle', 'dominant-baseline': 'middle', fill: COLORS.ink, 'font-size': 15, 'font-weight': 700, 'font-family': 'Inter, system-ui, sans-serif' }, badge);
        badgeText.textContent = (occupancy.label || 'Lote') + (occupancy.count != null ? ' · ' + occupancy.count : '');
      }
    });
  }

  window.MilkPastureBoard = { draw: draw };
})();
