"""
inject_graph_ui.py — Appends the Graph Network UI module to aml_monitor.html.
Run once: python inject_graph_ui.py
"""
import os

HTML_PATH = os.path.join(os.path.dirname(__file__), "src", "api", "aml_monitor.html")

GRAPH_MODULE = r"""
        <!-- ═══════════════════════════════════════════════════
             GRAPH NETWORK MODULE  (injected by inject_graph_ui.py)
             ═══════════════════════════════════════════════════ -->
        <style>
            .graph-shell{display:flex;gap:16px;flex:1;min-height:0;height:calc(100vh - 290px);}
            .graph-canvas-wrap{flex:1;background:var(--bg-card);border:1px solid var(--border-dim);border-radius:var(--radius-md);position:relative;min-height:0;overflow:hidden;}
            #graph-canvas-container{position:absolute;inset:0;top:44px;}
            .graph-profile-panel{width:290px;background:var(--bg-card);border:1px solid var(--border-dim);border-radius:var(--radius-md);overflow-y:auto;flex-shrink:0;}
            .graph-legend{display:flex;gap:12px;font-size:0.65rem;color:var(--text-muted);align-items:center;flex-wrap:wrap;}
            .graph-legend span{display:flex;align-items:center;gap:4px;}
            .gldot{width:8px;height:8px;border-radius:50%;display:inline-block;}
        </style>
        <script>
            var _graphSim = null;

            function openGraphForAccount(id) {
                var el = document.getElementById("graph-account-search");
                if (el) el.value = id;
                fetchAndRenderGraph(id);
            }

            async function fetchAndRenderGraph(accountId) {
                if (!accountId) return;
                var depthEl = document.getElementById("graph-depth-slider");
                var d = depthEl ? parseInt(depthEl.value) : 2;
                var s = document.getElementById("graph-status");
                if (s) s.textContent = "Loading...";
                try {
                    var tok = localStorage.getItem("aml_token");
                    var hdr = tok ? {Authorization:"Bearer "+tok} : {};
                    var sgR = await fetch(API+"/graph/subgraph/"+accountId+"?depth="+d, {headers:hdr});
                    var rR  = await fetch(API+"/graph/risk/"+accountId, {headers:hdr});
                    if (!sgR.ok) {
                        if (s) s.textContent = sgR.status===503 ? "Neo4j offline" : "Error loading graph";
                        return;
                    }
                    var sg = await sgR.json();
                    if (s) s.textContent = sg.node_count+" nodes · "+sg.link_count+" edges";
                    renderD3Graph(sg.nodes, sg.links, accountId);
                    if (rR.ok) renderGraphRiskProfile(accountId, await rR.json());
                } catch(e) {
                    if (s) s.textContent = "Graph API unavailable";
                }
            }

            function renderD3Graph(nodes, links, focusId) {
                var c = document.getElementById("graph-canvas-container");
                if (!c) return;
                c.innerHTML = "";
                var W = c.clientWidth || 700, H = c.clientHeight || 500;
                var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
                svg.setAttribute("width", W); svg.setAttribute("height", H);
                svg.style.cssText = "position:absolute;inset:0;width:100%;height:100%;cursor:grab;";
                var defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
                [["an","#243347"],["af","#2dd4bf"]].forEach(function(a) {
                    var m = document.createElementNS("http://www.w3.org/2000/svg", "marker");
                    m.setAttribute("id",a[0]); m.setAttribute("markerWidth","8"); m.setAttribute("markerHeight","6");
                    m.setAttribute("refX","8"); m.setAttribute("refY","3"); m.setAttribute("orient","auto");
                    var p = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
                    p.setAttribute("points","0 0,8 3,0 6"); p.setAttribute("fill",a[1]);
                    m.appendChild(p); defs.appendChild(m);
                });
                svg.appendChild(defs);
                var g = document.createElementNS("http://www.w3.org/2000/svg", "g");
                svg.appendChild(g); c.appendChild(svg);

                var tr = {x:0,y:0,k:1}, isDrag = false, lp = null;
                var applyTr = function(){g.setAttribute("transform","translate("+tr.x+","+tr.y+") scale("+tr.k+")");};
                svg.addEventListener("wheel", function(e){e.preventDefault(); tr.k=Math.max(.2,Math.min(4,tr.k*(e.deltaY<0?1.1:.9))); applyTr();});
                svg.addEventListener("mousedown", function(e){isDrag=true; lp={x:e.clientX,y:e.clientY}; svg.style.cursor="grabbing";});
                svg.addEventListener("mouseup", function(){isDrag=false; svg.style.cursor="grab";});
                svg.addEventListener("mousemove", function(e){if(!isDrag||!lp)return; tr.x+=e.clientX-lp.x; tr.y+=e.clientY-lp.y; lp={x:e.clientX,y:e.clientY}; applyTr();});

                var nm = {};
                nodes.forEach(function(n){ nm[n.id]=n; n.x=W/2+(Math.random()-.5)*280; n.y=H/2+(Math.random()-.5)*280; });

                var les = links.filter(function(l){ return l.type==="SENT"; }).map(function(l){
                    var src = nm[l.source && l.source.id ? l.source.id : l.source];
                    var tgt = nm[l.target && l.target.id ? l.target.id : l.target];
                    if(!src||!tgt) return null;
                    var el = document.createElementNS("http://www.w3.org/2000/svg","line");
                    var foc = src.id===focusId || tgt.id===focusId;
                    el.setAttribute("stroke", foc?"#2dd4bf":"#243347");
                    el.setAttribute("stroke-width","1.5");
                    el.setAttribute("marker-end","url(#"+(foc?"af":"an")+")");
                    el._s=src; el._t=tgt;
                    g.insertBefore(el, g.firstChild);
                    return el;
                }).filter(Boolean);

                nodes.forEach(function(n){
                    var isFocus = n.id===focusId, isAcc = n.type==="account";
                    var col = isFocus?"#2dd4bf" : n.type==="device"?"#a855f7" : n.type==="ip"?"#34d399":"#60a5fa";
                    var r = isFocus?14 : isAcc?10 : 7;
                    var cc = document.createElementNS("http://www.w3.org/2000/svg","circle");
                    cc.setAttribute("r",r);
                    cc.setAttribute("fill",isFocus?"#2dd4bf":"#182231");
                    cc.setAttribute("stroke",col);
                    cc.setAttribute("stroke-width",isFocus?"3":"1.5");
                    cc.style.cursor = "pointer";
                    if (isAcc) {
                        (function(nid){
                            cc.addEventListener("click", function(){
                                document.getElementById("graph-account-search").value = nid;
                                fetchAndRenderGraph(nid);
                                renderGraphRiskProfileFromFetch(nid);
                            });
                        })(n.id);
                    }
                    var lbl = document.createElementNS("http://www.w3.org/2000/svg","text");
                    lbl.textContent = (n.label||n.id).slice(0,12);
                    lbl.setAttribute("fill", isFocus?"#2dd4bf":"#94a3b8");
                    lbl.setAttribute("font-size","9");
                    lbl.setAttribute("font-family","IBM Plex Mono,monospace");
                    lbl.setAttribute("text-anchor","middle");
                    lbl.setAttribute("dy", String(r+11));
                    lbl.style.pointerEvents = "none";
                    n._c=cc; n._l=lbl;
                    g.appendChild(cc); g.appendChild(lbl);
                });

                var step = 0;
                var sim = setInterval(function(){
                    for (var i=0; i<nodes.length; i++) {
                        for (var j=i+1; j<nodes.length; j++) {
                            var dx=nodes[j].x-nodes[i].x, dy=nodes[j].y-nodes[i].y;
                            var d2=dx*dx+dy*dy+1, f=3000/d2;
                            nodes[i].x-=dx*f; nodes[i].y-=dy*f;
                            nodes[j].x+=dx*f; nodes[j].y+=dy*f;
                        }
                    }
                    links.forEach(function(l){
                        var s = nm[l.source && l.source.id ? l.source.id : l.source];
                        var t = nm[l.target && l.target.id ? l.target.id : l.target];
                        if(!s||!t) return;
                        var dx=t.x-s.x, dy=t.y-s.y, dd=Math.sqrt(dx*dx+dy*dy)||1, fo=(dd-110)*.04;
                        s.x+=dx/dd*fo; s.y+=dy/dd*fo; t.x-=dx/dd*fo; t.y-=dy/dd*fo;
                    });
                    nodes.forEach(function(n){ n.x+=(W/2-n.x)*.006; n.y+=(H/2-n.y)*.006; });
                    nodes.forEach(function(n){
                        if(n._c){ n._c.setAttribute("cx",n.x); n._c.setAttribute("cy",n.y); }
                        if(n._l){ n._l.setAttribute("x",n.x);  n._l.setAttribute("y",n.y);  }
                    });
                    les.forEach(function(el){
                        if(el._s&&el._t){
                            el.setAttribute("x1",el._s.x); el.setAttribute("y1",el._s.y);
                            el.setAttribute("x2",el._t.x); el.setAttribute("y2",el._t.y);
                        }
                    });
                    if(++step>150) clearInterval(sim);
                }, 16);
                if (_graphSim) clearInterval(_graphSim);
                _graphSim = sim;
            }

            function renderGraphRiskProfile(aid, risk) {
                var panel = document.getElementById("graph-risk-profile");
                if (!panel) return;
                var gf = risk.graph_features || {};
                var sc = risk.graph_risk_score || 0;
                var col = sc>=.8?"var(--red)":sc>=.6?"var(--orange)":sc>=.3?"var(--yellow)":"var(--green)";
                var flag = function(v,l){ return v ? '<span style="color:var(--red);font-weight:700">'+l+' \u26a0</span>' : '<span style="color:var(--green)">'+l+' \u2713</span>'; };
                var pats = (risk.graph_patterns||[]).map(function(p){
                    var c = p.severity==="critical"?"var(--red)":p.severity==="high"?"var(--orange)":"var(--yellow)";
                    var lb = {round_tripping:"Round-Tripping",smurfing:"Smurfing",layering_chain:"Layering Chain"}[p.pattern]||p.pattern;
                    return '<div style="border-left:2px solid '+c+';padding:6px 10px;background:var(--bg-void);margin-top:5px;border-radius:0 2px 2px 0;font-size:0.72rem;"><span style="font-size:0.58rem;color:'+c+';font-weight:700;text-transform:uppercase;">'+p.severity+'</span><span style="color:var(--text-primary);margin-left:6px;">'+lb+'</span></div>';
                }).join("");

                panel.innerHTML =
                    '<div style="padding:14px 16px;border-bottom:1px solid var(--border-dim);">'
                    +'<div style="font-size:0.65rem;color:var(--text-muted);text-transform:uppercase;letter-spacing:1px;margin-bottom:6px;">Account Risk Profile</div>'
                    +'<div style="font-size:1rem;font-weight:700;color:var(--magenta);font-family:var(--font-mono);">'+aid+'</div></div>'
                    +'<div style="padding:14px 16px;border-bottom:1px solid var(--border-dim);">'
                    +'<div style="text-align:center;margin-bottom:12px;">'
                    +'<div style="font-size:2.4rem;font-weight:700;color:'+col+';font-family:var(--font-sans);">'+sc.toFixed(2)+'</div>'
                    +'<div style="font-size:0.6rem;color:var(--text-muted);text-transform:uppercase;letter-spacing:1.2px;">Graph Risk Score</div></div>'
                    +'<div style="display:grid;gap:6px;font-size:0.72rem;">'
                    +'<div style="display:flex;justify-content:space-between;"><span style="color:var(--text-muted)">Degree In</span><span>'+(gf.degree_in||0)+'</span></div>'
                    +'<div style="display:flex;justify-content:space-between;"><span style="color:var(--text-muted)">Degree Out</span><span>'+(gf.degree_out||0)+'</span></div>'
                    +'<div style="display:flex;justify-content:space-between;"><span style="color:var(--text-muted)">Counterparties</span><span>'+(gf.unique_counterparties||0)+'</span></div>'
                    +'<div style="display:flex;justify-content:space-between;"><span style="color:var(--text-muted)">Shared Devices</span><span>'+(gf.shared_device_accounts||0)+'</span></div>'
                    +'<div style="display:flex;justify-content:space-between;"><span style="color:var(--text-muted)">Shared IPs</span><span>'+(gf.shared_ip_accounts||0)+'</span></div>'
                    +'<div style="display:flex;justify-content:space-between;"><span style="color:var(--text-muted)">Chain Depth</span><span>'+(gf.max_chain_depth||0)+'</span></div>'
                    +'<div style="display:flex;justify-content:space-between;"><span style="color:var(--text-muted)">24h Volume</span><span>$'+(gf.total_volume_24h||0).toLocaleString("en",{maximumFractionDigits:0})+'</span></div>'
                    +'<div style="margin-top:4px;">'+flag(gf.has_cycle,"Cycle Detected")+'</div>'
                    +'<div>'+flag(gf.rapid_fan_in,"Rapid Fan-In")+'</div>'
                    +'</div></div>'
                    +'<div style="padding:14px 16px;">'
                    +'<div style="font-size:0.68rem;color:var(--cyan);text-transform:uppercase;letter-spacing:1px;margin-bottom:6px;">Active Patterns</div>'
                    +(pats || '<div style="font-size:0.75rem;color:var(--text-muted);">No patterns detected</div>')
                    +'</div>';
            }

            async function renderGraphRiskProfileFromFetch(aid) {
                try {
                    var tok = localStorage.getItem("aml_token");
                    var res = await fetch(API+"/graph/risk/"+aid, {headers:tok?{Authorization:"Bearer "+tok}:{}});
                    if (res.ok) renderGraphRiskProfile(aid, await res.json());
                } catch(e) {}
            }

            async function loadGraphPatternCount() {
                try {
                    var tok = localStorage.getItem("aml_token");
                    if (!tok) return;
                    var res = await fetch(API+"/graph/patterns?page=1&page_size=1", {headers:{Authorization:"Bearer "+tok}});
                    if (!res.ok) return;
                    var d = await res.json();
                    var el = document.getElementById("stat-graph-alerts");
                    var badge = document.getElementById("graph-alert-badge");
                    if (el) el.textContent = d.total;
                    if (badge && d.total>0) badge.textContent = "("+d.total+")";
                } catch(e) {}
            }

            // Inject Graph Network tab into main
            (function(){
                var main = document.querySelector("main.main");
                if (!main) return;
                var div = document.createElement("div");
                div.className = "tab-view";
                div.id = "tab-graph";

                var controls = document.createElement("div");
                controls.style.cssText = "display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:2px 0 6px;";
                controls.innerHTML =
                    '<input type="text" id="graph-account-search" placeholder="Enter account ID\u2026" class="search-input" style="width:220px;" onkeydown="if(event.key===\'Enter\')fetchAndRenderGraph(this.value.trim())"/>'
                    +'<button class="pill-btn" onclick="fetchAndRenderGraph(document.getElementById(\'graph-account-search\').value.trim())">Load Graph</button>'
                    +'<div style="display:flex;align-items:center;gap:6px;font-size:0.72rem;color:var(--text-muted);">Depth: <input type="range" id="graph-depth-slider" min="1" max="4" value="2" style="width:70px;accent-color:var(--cyan);" oninput="document.getElementById(\'graph-depth-val\').textContent=this.value"/><span id="graph-depth-val">2</span></div>'
                    +'<span id="graph-status" style="font-size:0.72rem;color:var(--text-muted);margin-left:auto;"></span>'
                    +'<div class="graph-legend"><span><span class="gldot" style="background:#2dd4bf;box-shadow:0 0 4px #2dd4bf80;"></span>Focus</span><span><span class="gldot" style="background:#60a5fa;"></span>Account</span><span><span class="gldot" style="background:#a855f7;"></span>Device</span><span><span class="gldot" style="background:#34d399;"></span>IP</span></div>';

                var shell = document.createElement("div");
                shell.className = "graph-shell";

                var canvasWrap = document.createElement("div");
                canvasWrap.className = "graph-canvas-wrap";
                var canvasContainer = document.createElement("div");
                canvasContainer.id = "graph-canvas-container";
                canvasContainer.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:var(--text-ghost);font-size:0.8rem;letter-spacing:1px;">[ENTER AN ACCOUNT ID TO VISUALISE ITS TRANSACTION NETWORK]</div>';
                canvasWrap.appendChild(canvasContainer);

                var profile = document.createElement("div");
                profile.className = "graph-profile-panel";
                profile.id = "graph-risk-profile";
                profile.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:200px;color:var(--text-ghost);font-size:0.75rem;letter-spacing:.5px;padding:20px;text-align:center;">Select an account to view<br>its risk profile</div>';

                shell.appendChild(canvasWrap);
                shell.appendChild(profile);
                div.appendChild(controls);
                div.appendChild(shell);
                main.appendChild(div);

                // Patch switchTab to handle the graph tab
                var _orig = window.switchTab;
                window.switchTab = function(name) {
                    if (_orig) _orig(name);
                    var tg = document.getElementById("tab-graph");
                    if (tg) {
                        if (name==="graph") tg.classList.add("active");
                        else tg.classList.remove("active");
                    }
                    if (name==="graph") loadGraphPatternCount();
                };
            })();

            // Load graph count on initial data load
            document.addEventListener("DOMContentLoaded", function(){
                var _origLD = window.loadData;
                if (_origLD) {
                    window.loadData = async function(){
                        await _origLD();
                        loadGraphPatternCount();
                    };
                }
            });
        </script>
    </body>
</html>
"""

def main():
    with open(HTML_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    old_ending = "    </body>\n</html>\n"
    if old_ending in content:
        content = content.replace(old_ending, GRAPH_MODULE, 1)
        with open(HTML_PATH, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"SUCCESS: Graph Network module injected into {HTML_PATH}")
    else:
        # Try with just </body></html> format
        old2 = "    </body>\n</html>"
        if old2 in content:
            content = content.replace(old2, GRAPH_MODULE.rstrip("\n"), 1)
            with open(HTML_PATH, "w", encoding="utf-8") as f:
                f.write(content)
            print("SUCCESS (variant 2)")
        else:
            print("ENDING NOT FOUND. Last 80 chars:", repr(content[-80:]))

if __name__ == "__main__":
    main()
