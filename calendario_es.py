# -*- coding: utf-8 -*-
import streamlit as st

_JS = """
(function () {
  var doc = window.parent.document;
  if (window.parent.__sigenCalEs) { return; }
  window.parent.__sigenCalEs = true;
  var MES = {January:'Enero', February:'Febrero', March:'Marzo', April:'Abril', May:'Mayo', June:'Junio', July:'Julio',
             August:'Agosto', September:'Septiembre', October:'Octubre', November:'Noviembre', December:'Diciembre'};
  var DIA = {Sunday:'Domingo', Monday:'Lunes', Tuesday:'Martes', Wednesday:'Miércoles', Thursday:'Jueves', Friday:'Viernes', Saturday:'Sábado',
             Su:'Do', Mo:'Lu', Tu:'Ma', We:'Mi', Th:'Ju', Fr:'Vi', Sa:'Sá'};
  var reMes = new RegExp('\\\\b(' + Object.keys(MES).join('|') + ')\\\\b', 'g');
  var reDia = new RegExp('\\\\b(' + ['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'].join('|') + ')\\\\b', 'g');
  function trad(t) {
    return t.replace(reMes, function (m) { return MES[m]; }).replace(reDia, function (m) { return DIA[m]; });
  }
  function traducir(raiz) {
    var cals = raiz.querySelectorAll('[data-baseweb="calendar"], [data-baseweb="popover"], [data-testid="stDateInputCalendar"]');
    cals.forEach(function (c) {
      var w = doc.createTreeWalker(c, NodeFilter.SHOW_TEXT, null);
      var n;
      while ((n = w.nextNode())) {
        var v = n.nodeValue, t = v.trim();
        if (!t) { continue; }
        var nv = (DIA[t] && t.length === 2) ? v.replace(t, DIA[t]) : trad(v);
        if (nv !== v) { n.nodeValue = nv; }
      }
      var cab = c.querySelectorAll('thead th');
      if (cab.length === 7) {
        var ES = ['Do', 'Lu', 'Ma', 'Mi', 'Ju', 'Vi', 'Sá'];
        cab.forEach(function (th, i) { if (th.textContent !== ES[i] && th.children.length === 0) { th.textContent = ES[i]; } });
      }
      c.querySelectorAll('[aria-label]').forEach(function (e) {
        var a = e.getAttribute('aria-label'), na = trad(a);
        if (na !== a) { e.setAttribute('aria-label', na); }
      });
    });
  }
  var pendiente = false;
  new MutationObserver(function () {
    if (pendiente) { return; }
    pendiente = true;
    setTimeout(function () { pendiente = false; traducir(doc); }, 30);
  }).observe(doc.body, {childList: true, subtree: true, characterData: true});
})();
"""


def calendarios_en_espanol():
    """Traduce al español los meses y días de los calendarios de las fechas."""
    try:
        st.html("<script>" + _JS + "</script>", unsafe_allow_javascript=True)
    except TypeError:
        import streamlit.components.v1 as components
        components.html("<script>" + _JS + "</script>", height=0)
