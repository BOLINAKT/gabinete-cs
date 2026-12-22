# -*- coding: utf-8 -*-
"""Altura automatica dos blocos HTML (22/12/2026, celular).

Os blocos do app sao components.html com ALTURA FIXA, calculada para a tela do computador. No celular o texto
quebra em mais linhas e o bloco ficava CORTADO (o cartao do confronto perdia MD3/MD5, avisos sumiam pela
metade) ou sobrava buraco em branco. Este script, posto dentro de cada bloco, mede o conteudo e ajusta a
moldura (iframe) e a caixa do Streamlit em volta dela (stElementContainer, que guarda a altura fixa em height e flex-basis) -- no celular e no computador. A altura fixa continua como ponto de partida: se o
script nao rodar, fica tudo como antes."""

SCRIPT = """<script>(function(){
function alt(){var b=document.body;if(!b)return 0;var cs=getComputedStyle(b),m=0;
for(var i=0;i<b.children.length;i++){var e=b.children[i],r=e.getBoundingClientRect();if(!r.height)continue;
m=Math.max(m,r.bottom+parseFloat(getComputedStyle(e).marginBottom||0));}
return Math.ceil(m+window.scrollY+parseFloat(cs.paddingBottom||0)+parseFloat(cs.marginBottom||0));}
function fit(){try{var f=window.frameElement;if(!f)return;var h=alt();
if(h<=8)return;var p=f.parentElement,caixa=p&&p.classList&&p.classList.contains('stElementContainer');
if(Math.abs(f.getBoundingClientRect().height-h)>2)f.style.height=h+'px';
if(caixa&&Math.abs(p.getBoundingClientRect().height-h)>2){p.style.height=h+'px';p.style.flex='0 0 '+h+'px';}}catch(e){}}
try{if(window.ResizeObserver){new ResizeObserver(fit).observe(document.body);}
if(window.frameElement&&window.MutationObserver){new MutationObserver(fit).observe(window.frameElement,
{attributes:true,attributeFilter:['height','style']});}}catch(e){}
window.addEventListener('load',fit);setTimeout(fit,60);setTimeout(fit,700);})();</script>"""
