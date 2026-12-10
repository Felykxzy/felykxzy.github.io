(function () {
  "use strict";
  var API = "https://api.opendota.com/api/", CDN = "https://cdn.cloudflare.steamstatic.com";
  var GROUPS = [
    { id: "all", n: "Все ранги", b: [1, 2, 3, 4, 5, 6, 7, 8] },
    { id: "low", n: "Рекрут–Рыцарь", b: [1, 2, 3] },
    { id: "mid", n: "Герой–Легенда", b: [4, 5] },
    { id: "high", n: "Властелин–Титан", b: [6, 7, 8] }
  ];
  var BR = ["Рекрут", "Страж", "Рыцарь", "Герой", "Легенда", "Властелин", "Божество", "Титан"];
  var ATTR = [["", "Все"], ["str", "Сила"], ["agi", "Ловкость"], ["int", "Интеллект"], ["all", "Универсал"]];
  var st = { grp: "all", attr: "", q: "", sort: "wr", cmp: "", heroes: [], byId: {}, hist: [], patch: null };
  var $ = function (id) { return document.getElementById(id); };
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function pct(x) { return (x * 100).toFixed(1).replace(".", ",") + "%"; }
  function get(url) { return fetch(url).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }); }
  function cached(key, url, ttl) {
    try { var c = JSON.parse(sessionStorage.getItem(key)); if (c && Date.now() - c.t < (ttl || 6e5)) return Promise.resolve(c.v); } catch (e) { }
    return get(url).then(function (v) { try { sessionStorage.setItem(key, JSON.stringify({ t: Date.now(), v: v })); } catch (e) { } return v; });
  }

  // сколько игр и побед у героя в группе рангов
  function sumGrp(h, g) {
    var p = 0, w = 0;
    g.b.forEach(function (i) { p += h[i + "_pick"] || 0; w += h[i + "_win"] || 0; });
    return [p, w];
  }
  function grpArr(h) { // 6 чисел для снимка: low, mid, high
    var o = [];
    ["low", "mid", "high"].forEach(function (id) { var s = sumGrp(h, GROUPS.filter(function (g) { return g.id === id; })[0]); o.push(s[0], s[1]); });
    return o;
  }
  function snapGrp(arr, gid) { // из снимка в нужную группу
    var idx = { low: [0], mid: [1], high: [2], all: [0, 1, 2] }[gid], p = 0, w = 0;
    idx.forEach(function (k) { p += arr[k * 2]; w += arr[k * 2 + 1]; });
    return [p, w];
  }

  function buildChips() {
    var r = $("rk"); r.innerHTML = "";
    GROUPS.forEach(function (g) { r.appendChild(chip(g.n, st.grp === g.id, function () { st.grp = g.id; buildChips(); render(); })); });
    var a = $("at"); a.innerHTML = "";
    ATTR.forEach(function (x) { a.appendChild(chip(x[1], st.attr === x[0], function () { st.attr = x[0]; buildChips(); render(); }, x[0])); });
  }
  function chip(t, on, fn, k) { var b = document.createElement("button"); if (k) b.setAttribute("data-k", k); b.className = "chip"; b.type = "button"; b.textContent = t; b.setAttribute("aria-pressed", on); b.onclick = fn; return b; }

  function baseSnap() {
    if (!st.cmp) return null;
    return st.hist.filter(function (s) { return s.d === st.cmp; })[0] || null;
  }
  var mode = "heroes", favorites = [];
  try { favorites = JSON.parse(localStorage.getItem("dota_favorites") || "[]"); if (!Array.isArray(favorites)) favorites = []; } catch(e) {}
  function render() {
    var g = GROUPS.filter(function (x) { return x.id === st.grp; })[0], base = baseSnap(), rows = [], tot = [];
    st.heroes.forEach(function (h) { tot.push(sumGrp(h, g)[0]); });
    tot.sort(function (a, b) { return a - b; });
    var minPick = Math.max(150, (tot[tot.length >> 1] || 0) * 0.25);
    st.heroes.forEach(function (h) {
      if (mode === "fav" && favorites.indexOf(h.id) === -1) return;
      if (st.attr && h.primary_attr !== st.attr) return;
      if (st.q && h.localized_name.toLowerCase().indexOf(st.q) < 0) return;
      var s = sumGrp(h, g), wr = s[0] ? s[1] / s[0] : 0, d = null;
      if (base && base.h[h.id]) { var b = snapGrp(base.h[h.id], g.id); if (b[0] > 100 && s[0] > 100) d = (wr - b[1] / b[0]) * 100; }
      rows.push({ h: h, p: s[0], wr: wr, d: d, low: s[0] < minPick });
    });
    var so = st.sort;
    rows.sort(function (a, b) {
      if (so === "pk") return b.p - a.p;
      if (so === "dl" || so === "dd") { var x = a.d === null ? -99 * (so === "dl" ? 1 : -1) : a.d, y = b.d === null ? -99 * (so === "dl" ? 1 : -1) : b.d; return so === "dl" ? y - x : x - y; }
      if (a.low !== b.low) return a.low ? 1 : -1;
      return b.wr - a.wr;
    });
    var ls = $("ls"); ls.innerHTML = "";
    ls.classList.toggle("meta-list", mode === "meta");
    $("sectionTitle").textContent = mode === "meta" ? "Мета патча" : mode === "fav" ? "Избранные герои" : "Все герои";
    $("so").hidden = mode === "meta";
    if (mode === "meta") {
      var eligible = rows.filter(function(r){return !r.low;});
      function ranking(title, data, metric) {
        var section = document.createElement("section"); section.className="meta-card";
        var head=document.createElement("h2");head.textContent=title;section.appendChild(head);
        if(!data.length){var empty=document.createElement("p");empty.className="sub";empty.textContent="Недостаточно данных";section.appendChild(empty);}
        data.slice(0,5).forEach(function(r,i){
          var b=document.createElement("button");b.type="button";b.className="meta-row";
          b.innerHTML='<span class="meta-rank">'+(i+1)+'</span><img alt="" src="'+CDN+esc((r.h.img||r.h.icon).split("?")[0])+'"><span class="meta-name">'+esc(r.h.localized_name)+'<small>'+r.p.toLocaleString("ru")+' игр</small></span><strong>'+metric(r)+'</strong>';
          b.onclick=function(){openHero(r.h);};section.appendChild(b);
        });ls.appendChild(section);
      }
      ranking("Лучший винрейт",eligible.slice().sort(function(a,b){return b.wr-a.wr;}),function(r){return pct(r.wr);});
      ranking("Самые популярные",eligible.slice().sort(function(a,b){return b.p-a.p;}),function(r){return r.p.toLocaleString("ru");});
      ranking("Набирают силу",eligible.filter(function(r){return r.d!==null&&r.d>0;}).sort(function(a,b){return b.d-a.d;}),function(r){return "+"+r.d.toFixed(1)+" п.п.";});
      ranking("Теряют позиции",eligible.filter(function(r){return r.d!==null&&r.d<0;}).sort(function(a,b){return a.d-b.d;}),function(r){return r.d.toFixed(1)+" п.п.";});
      return;
    }
    if (!rows.length) { ls.innerHTML = '<p class="note">Ничего не найдено.</p>'; return; }
    rows.forEach(function (r, i) {
      var b = document.createElement("button"); b.type = "button"; b.className = "h"; b.setAttribute("data-a", r.h.primary_attr || "");
      var dd = r.d === null ? "" : '<span class="d ' + (r.d > 0.05 ? "up" : r.d < -0.05 ? "dn" : "fl") + '">' + (r.d > 0.05 ? "▲ +" : r.d < -0.05 ? "▼ " : "• ") + r.d.toFixed(1).replace(".", ",") + '</span>';
      b.innerHTML = '<img class="ic" loading="lazy" alt="" src="' + CDN + esc((r.h.img || r.h.icon).replace(/\?.*$/, "")) + '"><div><div class="nm">' + esc(r.h.localized_name) + '</div><div class="sub">' + r.p.toLocaleString("ru") + " игр" + (r.low ? " · мало данных" : "") + '</div><div class="bar"><i style="width:' + Math.max(4, Math.min(100, (r.wr - .4) / .2 * 100)) + '%"></i></div></div><div class="wr">' + pct(r.wr) + dd + "</div>";
      b.onclick = function () { openHero(r.h); };
      ls.appendChild(b);
    });
  }

  // карточка героя
  var ITEMS = null;
  function loadItems() {
    if (ITEMS) return Promise.resolve(ITEMS);
    try { var c = JSON.parse(localStorage.getItem("dota_items")); if (c && Date.now() - c.t < 7 * 864e5) { ITEMS = c.v; return Promise.resolve(ITEMS); } } catch (e) { }
    return get(API + "constants/items").then(function (all) {
      var m = {};
      Object.keys(all).forEach(function (k) { var it = all[k]; if (it && it.id) m[it.id] = { n: it.dname || k, i: (it.img || "").replace(/\?.*$/, ""), c: it.cost || 0, q: it.qual || "", k: k }; });
      ITEMS = m; try { localStorage.setItem("dota_items", JSON.stringify({ t: Date.now(), v: m })); } catch (e) { }
      return m;
    });
  }
  var guideRequest = 0;
  function guide(h) {
    var roles = h.roles || [], has = function (r) { return roles.indexOf(r) !== -1; };
    var stages = has("Carry") ? ["Добивай крипов и сохраняй ресурсы на линии.", "Фарми безопасные участки карты, участвуй в боях после ключевых предметов.", "Следи за позиционированием и выбирай момент для атаки."] : has("Initiator") ? ["Контролируй линию и следи за ресурсами для способностей.", "Согласовывай начало командных боёв с союзниками.", "Не начинай бой без готовности команды."] : has("Support") ? ["Помогай союзнику на линии и контролируй обзор.", "Обеспечивай обзор и перемещайся вместе с командой.", "Сохраняй дистанцию и ресурсы для помощи союзникам."] : ["Получай опыт и золото на линии.", "Играй вокруг целей команды и ключевых предметов.", "Следи за позиционированием и готовностью команды."];
    return '<h3>Как играть</h3><p class="sub">Общие советы по роли героя, не индивидуальная стратегия патча.</p><div class="guide-stages">' + stages.map(function(t,i){return '<section><b>'+["0–10 мин · Линия","10–25 мин · Середина игры","25+ мин · Поздняя игра"][i]+'</b><p>'+esc(t)+'</p></section>';}).join("")+'</div>';
  }
  function heroBanner(h,s) {
    var total = st.heroes.reduce(function(n,x){return n+sumGrp(x,GROUPS[0])[0];},0);
    var art = (h.img || h.icon || "").replace(/\?.*$/, "");
    var pick = total ? pct(s[0]*10/total) : "—";
    return '<div class="hero-banner"><img alt="" src="'+CDN+esc(art)+'"><div class="hero-name">'+esc(h.localized_name)+'</div><button class="x" type="button" aria-label="Назад" id="cl">‹</button></div><p class="hero-roles">'+esc((h.roles||[]).join(" · "))+'</p><div class="hero-stats"><div><strong>'+(s[0]?pct(s[1]/s[0]):"—")+'</strong><small>Винрейт</small></div><div><strong>'+pick+'</strong><small>Пикрейт (оценка)</small></div><div><strong>'+s[0].toLocaleString("ru")+'</strong><small>Игр</small></div></div><p class="sub">Все ранги · OpenDota</p>';
  }
  function openHero(h) {
    var dl = $("dl"), sh = $("sh"), request = ++guideRequest;
    var g = GROUPS[0], br = [];
    for (var i = 1; i <= 8; i++) { var p = h[i + "_pick"] || 0; br.push([p, p ? (h[i + "_win"] || 0) / p : 0]); }
    var s = sumGrp(h, g);
    sh.innerHTML = heroBanner(h,s) +
      "<h3>Винрейт по рангам</h3>" + '<div class="rk">' + br.map(function (x, k) { return "<div>" + (x[0] > 200 ? "<span>" + (x[1] * 100).toFixed(0) + "</span><b style=\"height:" + Math.max(4, Math.min(100, (x[1] - .4) / .2 * 100)) + '%"></b>' : "<span>–</span><b style=\"height:3px;opacity:.3\"></b>") + "<small>" + BR[k].slice(0, 4) + "</small></div>"; }).join("") + "</div>" +
      guide(h) + '<div id="det"><div class="sk" style="margin-top:16px"></div></div>';
    var det = $("det"), tabs = document.createElement("div"), stats = document.createElement("section"), tips = document.createElement("section"), skills = document.createElement("section"), builds = document.createElement("section");
    var rank = sh.querySelector(".rk"), heading = rank.previousElementSibling, guideHeading = sh.querySelector(".guide-stages").previousElementSibling.previousElementSibling;
    stats.appendChild(heading); stats.appendChild(rank);
    while (guideHeading && guideHeading.parentNode === sh && guideHeading !== det) { var next = guideHeading.nextElementSibling; tips.appendChild(guideHeading); guideHeading = next; }
    tabs.className = "guide-tabs"; tabs.setAttribute("role","tablist");
    sh.insertBefore(tabs,det); sh.insertBefore(builds,det); builds.appendChild(det); sh.appendChild(skills); sh.appendChild(tips); sh.appendChild(stats);
    var panels = [builds,skills,tips,stats];
    ["Сборка","Скиллы","Гайд","Стат."].forEach(function(label,i){var b=document.createElement("button");b.type="button";b.textContent=label;b.setAttribute("role","tab");b.onclick=function(){panels.forEach(function(p,j){p.hidden=i!==j;tabs.children[j].setAttribute("aria-selected",i===j);});};tabs.appendChild(b);});
    tabs.children[0].click();
    var fav=document.createElement("button");fav.className="favbtn";fav.type="button";function favLabel(){fav.textContent=favorites.indexOf(h.id)>=0?"★ В избранном":"☆ В избранное";}favLabel();fav.onclick=function(){var i=favorites.indexOf(h.id);if(i>=0)favorites.splice(i,1);else favorites.push(h.id);try{localStorage.setItem("dota_favorites",JSON.stringify(favorites));}catch(e){}favLabel();if(mode==="fav")render();};sh.insertBefore(fav,tabs);
    skills.textContent="Загружаю способности…";
    Promise.all([cached("ha2",API+"constants/hero_abilities",864e5),cached("ab2",API+"constants/abilities",864e5)]).then(function(data){
      if(request!==guideRequest||!dl.open)return;
      var hero=data[0][h.name]||{}, abilities=data[1];
      var keys=(hero.abilities||[]).filter(function(k){return abilities[k]&&k!=="generic_hidden";});
      var talents=hero.talents||[];
      function talent(t){var a=abilities[t.name]||{};return esc(a.dname||t.name);}
      var tree=[25,20,15,10].map(function(level){var pair=talents.filter(function(t){return Number(t.level)===level;});if(pair.length!==2&&talents.length===8)pair=talents.slice((level-10)/5*2,(level-10)/5*2+2);return '<div class="talent-row"><div>'+ (pair[0]?talent(pair[0]):"—")+'</div><b>'+level+'</b><div>'+(pair[1]?talent(pair[1]):"—")+'</div></div>';}).join("");
      skills.innerHTML="<h3>Способности</h3>"+keys.map(function(k){var a=abilities[k];return '<div class="vr">'+(a.img?'<img class="ic" alt="" src="'+CDN+esc(a.img)+'">':"")+esc(a.dname||k)+'</div>';}).join("")+'<h3>Древо талантов</h3><div class="talent-tree">'+tree+'</div><h3>Порядок прокачки</h3><div id="skillorder" class="sub">Загрузка статистики профессиональных матчей…</div>';
      cached("skillpro"+h.id,API+"heroes/"+h.id+"/matches",6e5).then(function(matches){
        if(request!==guideRequest||!dl.open)return;
        var ids=(matches||[]).slice(0,8);
        return Promise.all(ids.map(function(m){return cached("skillmatch"+m.match_id,API+"matches/"+m.match_id,864e5).catch(function(){return null;});})).then(function(results){
          if(request!==guideRequest||!dl.open)return;
          var sequences=results.filter(Boolean).map(function(m){return (m.players||[]).find(function(p){return p.hero_id===h.id&&Array.isArray(p.ability_upgrades_arr);});}).filter(Boolean).map(function(p){return p.ability_upgrades_arr;}).filter(function(a){return a.length>=6;});
          var target=$("skillorder");if(!target)return;
          if(!sequences.length){target.textContent="Нет доступных данных прокачки.";return;}
          var counts={};sequences.forEach(function(a){var k=a.slice(0,15).join(",");counts[k]=(counts[k]||0)+1;});
          var best=Object.keys(counts).sort(function(a,b){return counts[b]-counts[a];})[0];
          var seq=best.split(",").map(Number);
          return cached("abilityids",API+"constants/ability_ids",864e5).then(function(map){
            if(request!==guideRequest||!dl.open)return;
            var names=seq.map(function(id){return map[id]||String(id);}), unique=names.filter(function(k,i){return names.indexOf(k)===i;});
            function label(k){return k==="special_bonus_attributes"?"+2 ко всем атрибутам":(abilities[k]||{}).dname||k;}
            target.innerHTML='<p class="sub">Очередность изучения в проф. матче, не точный уровень героя.</p>'+[0,8].map(function(offset){var part=names.slice(offset,offset+8);if(!part.length)return "";return '<div style="display:grid;grid-template-columns:minmax(65px,1.5fr) repeat('+part.length+',minmax(0,1fr));gap:4px;align-items:center;margin-bottom:16px"><span></span>'+part.map(function(k,i){return '<b style="text-align:center;font-size:11px">'+(offset+i+1)+'</b>';}).join("")+unique.filter(function(k){return part.indexOf(k)>=0;}).map(function(k){var a=abilities[k]||{};return '<span style="font-size:10px;overflow-wrap:anywhere">'+(a.img?'<img style="width:30px;height:30px" alt="'+esc(label(k))+'" src="'+CDN+esc(a.img)+'">':esc(label(k)))+'</span>'+part.map(function(v){return '<i style="aspect-ratio:1;border-radius:3px;background:'+(v===k?"#c69a51":"#25262c")+'"></i>';}).join("");}).join("")+'</div>';}).join("");
            [25,20,15,10].forEach(function(level,i){var pair=talents.filter(function(t){return Number(t.level)===level;});if(pair.length!==2&&talents.length===8)pair=talents.slice((level-10)/5*2,(level-10)/5*2+2);pair.forEach(function(t,j){if(names.indexOf(t.name)>=0){var el=skills.querySelectorAll(".talent-row")[i].children[j===0?0:2];el.style.background="#594322";el.style.color="#ffe2a4";}});});
          });
        });
      }).catch(function(){if(request===guideRequest&&dl.open&&$("skillorder"))$("skillorder").textContent="Статистика прокачки недоступна.";});
    }).catch(function(){skills.textContent="Не удалось загрузить способности.";});
    $("cl").onclick = function () { dl.close(); };
    if (!dl.open) dl.showModal();
    dl.scrollTop = 0;
    Promise.all([loadItems(), cached("ip" + h.id, API + "heroes/" + h.id + "/itemPopularity"),
      cached("mu" + h.id, API + "heroes/" + h.id + "/matchups").catch(function () { return []; }),
      cached("tm" + h.id, API + "scenarios/itemTimings?hero_id=" + h.id).catch(function () { return []; })]).then(function (r) {
      if (request !== guideRequest || !dl.open) return;
      var items = r[0], pop = r[1], mu = r[2], tm = r[3], out = "";
      var PH = [["start_game_items", "Старт"], ["early_game_items", "Начало игры"], ["mid_game_items", "Середина"], ["late_game_items", "Конец игры"]];
      out += "<h3>Что собирать</h3><p class=\"sub\">Популярные предметы по стадиям игры, не обязательный порядок покупки.</p>";
      PH.forEach(function (ph) {
        var o = pop[ph[0]] || {}, arr = Object.keys(o).map(function (id) { return [items[id], o[id]]; }).filter(function (x) {
          var it = x[0]; if (!it) return false; if (/^recipe/.test(it.k)) return false;
          if (ph[0] !== "start_game_items" && (it.q === "consumable" || it.c < 400)) return false; return true;
        }).sort(function (a, b) { return b[1] - a[1]; }).slice(0, 6);
        if (!arr.length) return;
        out += '<div class="ph">' + ph[1] + '</div><div class="items">' + arr.map(function (x) { return '<div class="it"><img loading="lazy" alt="" src="' + CDN + esc(x[0].i) + '" onerror="this.style.visibility=\'hidden\'">' + esc(x[0].n) + "</div>"; }).join("") + "</div>";
      });
      // тайминги: во сколько куплен предмет и какой винрейт, если успел к этому времени
      var byKey = {}; Object.keys(items).forEach(function (id) { byKey[items[id].k] = items[id]; });
      var tg = {}, times = {};
      (tm || []).forEach(function (x) { var g = +x.games, w = +x.wins; if (!byKey[x.item] || !g) return; (tg[x.item] = tg[x.item] || { n: 0, c: {} }).n += g; tg[x.item].c[x.time] = [g, w]; times[x.time] = 1; });
      var tl = Object.keys(times).map(Number).sort(function (a, b) { return a - b; });
      var ti = Object.keys(tg).filter(function (k) { return tg[k].n >= 80; }).sort(function (a, b) { return tg[b].n - tg[a].n; }).slice(0, 7);
      if (ti.length) {
        out += "<h3>Тайминги предметов</h3><p class=\"sub\" style=\"margin:0 0 8px\">Цифра в клетке: винрейт героя, если предмет собран к этой минуте. Зелёная клетка значит, что так играть выгоднее. Серая значит, что данных мало.</p>";
        ti.forEach(function (k) {
          var it = byKey[k], row = tg[k], best = -1, bw = 0;
          tl.forEach(function (t) { var c = row.c[t]; if (c && c[0] >= 25) { var w = c[1] / c[0]; if (w > bw) { bw = w; best = t; } } });
          out += '<div class="tmr"><div class="tmh"><img class="ic" loading="lazy" alt="" src="' + CDN + esc(it.i) + '" onerror="this.style.visibility=\'hidden\'"><b>' + esc(it.n) + "</b></div><div class=\"tmg\" style=\"grid-template-columns:repeat(" + tl.length + ',1fr)">' +
            tl.map(function (t) { var c = row.c[t], lbl = Math.floor(t / 60) + (t % 60 ? ":" + String(t % 60).padStart(2, "0") : ""); if (!c || c[0] < 25) return '<div class="tc0"><small>' + lbl + "</small><span>–</span></div>"; var w = c[1] / c[0]; return '<div class="' + (t === best ? "tcb" : w >= .5 ? "tcu" : "tcd") + '"><small>' + lbl + "</small><span>" + Math.round(w * 100) + "</span></div>"; }).join("") + "</div></div>";
        });
      }
      // матчапы: игр мало, поэтому считаем со сглаживанием и прячем совсем редкие
      var list = mu.filter(function (m) { return m.games_played >= 12 && st.byId[m.hero_id]; }).map(function (m) { return { h: st.byId[m.hero_id], wr: m.wins / m.games_played, n: m.games_played, s: (m.wins + 8) / (m.games_played + 16) }; });
      list.sort(function (a, b) { return b.s - a.s; });
      function vr(arr) { return arr.map(function (x) { return '<div class="vr"><img class="ic" alt="" src="' + CDN + esc(x.h.icon.replace(/\?.*$/, "")) + '">' + esc(x.h.localized_name) + "<em class=\"" + (x.wr >= .5 ? "up" : "dn") + '">' + pct(x.wr) + " <small>" + x.n + " игр</small></em></div>"; }).join(""); }
      out += '<h3>Против кого играть</h3>';
      if (list.length >= 4) out += '<div class="vs"><div><div class="ph">Силён против</div>' + vr(list.slice(0, 6)) + '</div><div><div class="ph">Слаб против</div>' + vr(list.slice(-6).reverse()) + "</div></div><p class=\"sub\">Игр на каждую пару мало, поэтому цифры примерные.</p>";
      else out += '<p class="sub">Пока мало данных по этому герою.</p>';
      $("det").innerHTML = out;
    }).catch(function () { if (request !== guideRequest || !dl.open) return; $("det").innerHTML = '<div class="err">Не получилось загрузить подробности. Проверь интернет и нажми на героя ещё раз.</div>'; });
  }

  function init() {
    ["heroes","meta","fav"].forEach(function(m){var b=$("nav"+m);if(b)b.onclick=function(){mode=m;["heroes","meta","fav"].forEach(function(k){$("nav"+k).setAttribute("aria-pressed",k===m);});render();};});
    var section = new URLSearchParams(location.search).get("section");
    if (section === "meta" || section === "fav") { mode = section; ["heroes","meta","fav"].forEach(function(k){$("nav"+k).setAttribute("aria-pressed",k===mode);}); }
    buildChips();
    $("q").oninput = function () { st.q = this.value.trim().toLowerCase(); render(); };
    $("so").onchange = function () { st.sort = this.value; render(); };
    $("cmp").onchange = function () { st.cmp = this.value; render(); };
    $("dl").addEventListener("click", function (e) { if (e.target === this) this.close(); });
    Promise.all([
      cached("hs", API + "heroStats", 3e5),
      get("data/history.json").catch(function () { return { snaps: [] }; }),
      cached("pt", API + "constants/patch", 36e5).catch(function () { return []; })
    ]).then(function (r) {
      st.heroes = r[0]; r[0].forEach(function (h) { st.byId[h.id] = h; });
      st.hist = (r[1].snaps || []).slice().sort(function (a, b) { return a.d < b.d ? -1 : 1; });
      var pt = r[2]; st.patch = pt && pt.length ? pt[pt.length - 1] : null;
      var meta = "Патч " + (st.patch ? st.patch.name : "?");
      if (st.patch && st.patch.date) meta += " · вышел " + new Date(st.patch.date).toLocaleDateString("ru", { day: "numeric", month: "long" });
      $("meta").textContent = meta + " · нажми на героя, чтобы увидеть сборку";
      // варианты сравнения
      var sel = $("cmp"), today = new Date(), opts = [];
      function dayBefore(n) { var t = new Date(today.getTime() - n * 864e5).toISOString().slice(0, 10); var c = st.hist.filter(function (s) { return s.d <= t; }); return c.length ? c[c.length - 1] : null; }
      var o7 = dayBefore(7), o30 = dayBefore(30), pp = null;
      if (st.patch && st.patch.date) { var pd = new Date(st.patch.date).toISOString().slice(0, 10); var cs = st.hist.filter(function (s) { return s.d <= pd; }); pp = cs.length ? cs[cs.length - 1] : null; }
      if (pp) opts.push([pp.d, "Изменение с патча " + st.patch.name]);
      if (o7) opts.push([o7.d, "Изменение за неделю"]);
      if (o30) opts.push([o30.d, "Изменение за месяц"]);
      sel.innerHTML = '<option value="">Без сравнения</option>' + opts.map(function (o) { return '<option value="' + o[0] + '">' + o[1] + "</option>"; }).join("");
      if (!opts.length) { sel.innerHTML = '<option value="">Сравнение появится через пару дней</option>'; sel.disabled = true; }
      else { st.cmp = opts[0][0]; sel.value = st.cmp; }
      render();
    }).catch(function () {
      $("meta").textContent = "";
      $("ls").innerHTML = '<div class="err">Не получилось загрузить данные OpenDota. Проверь интернет и обнови страницу. Иногда сервис сам просит подождать минуту.</div>';
    });
  }
  init();
})();
