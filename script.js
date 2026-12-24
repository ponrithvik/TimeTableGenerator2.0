const GRADES = ["Prep 1", "Prep 2", ...Array.from({ length: 12 }, (_, i) => String(i + 1))];
const LEVELS = [["Pre-Primary", 0, 1], ["Primary", 2, 6], ["Middle", 7, 9], ["High", 10, 13]];
const $ = (s, r = document) => r.querySelector(s);
const clamp = (n, a, b) => Math.min(b, Math.max(a, Number.isFinite(n) ? Math.floor(n) : a));
const gname = i => (i < 2 ? GRADES[i] : "Grade " + GRADES[i]);
const gradeOpts = sel => GRADES.map((_, i) => `<option value="${i}" ${i === sel ? "selected" : ""}>${gname(i)}</option>`).join("");

function buildLevels() {
    const box = $("#levels");
    LEVELS.forEach(([name, a, b]) => {
        const d = document.createElement("details");
        d.className = "level";
        d.dataset.level = name;
        d.innerHTML = `<summary>${name} School</summary>
            <label><input type="checkbox" class="inc" ${name === "Primary" ? "checked" : ""}> Include</label><br>
            <label>Days per week:</label> <select class="days"><option>5</option><option selected>6</option></select>
            <label>Periods per day:</label> <input type="number" class="periods" min="1" max="12" value="8">
            <label>Max periods per teacher per day:</label> <input type="number" class="maxDay" min="1" max="12" value="6"><br>
            <label>From</label> <select class="g1">${gradeOpts(a)}</select>
            <label>to</label> <select class="g2">${gradeOpts(b)}</select>
            <label>Subjects:</label> <input type="number" class="nsub" min="1" max="15" value="6">
            <input type="button" value="Set up" class="setup">
            <p class="msg"></p><div class="detail"></div>`;
        $(".setup", d).onclick = () => setup(d);
        box.appendChild(d);
    });
}

function setup(d) {
    const g1 = clamp(+$(".g1", d).value, 0, 13), g2 = clamp(+$(".g2", d).value, 0, 13);
    const n = clamp(+$(".nsub", d).value, 1, 15);
    if (g1 > g2) { $(".msg", d).textContent = "'From' must not be after 'to'."; return; }
    $(".msg", d).textContent = "";
    let h = "<h3>Sections per grade</h3>";
    for (let g = g1; g <= g2; g++)
        h += `<label>${gname(g)}:</label> <input type="number" class="sec" data-g="${g}" min="1" max="10" value="2"> `;
    h += "<h3>Subjects (name, sessions per week, no. of teachers, teacher names)</h3>";
    for (let i = 1; i <= n; i++)
        h += `<div class="subj"><input type="text" class="sn" maxlength="30" placeholder="Subject ${i}">
            <input type="number" class="sp" min="1" max="72" placeholder="/wk">
            <input type="number" class="st" min="1" max="20" value="1">
            <input type="text" class="tn" maxlength="400" placeholder="Names, comma separated"></div>`;
    $(".detail", d).innerHTML = h;
}

function loadTeachers() {
    const old = {};
    document.querySelectorAll(".av").forEach(i => { old[i.dataset.t.toLowerCase()] = i.value; });
    const list = $("#availList");
    list.replaceChildren();
    const seen = new Set();
    document.querySelectorAll(".level:not(#availBox)").forEach(d => {
        if (!$(".inc", d) || !$(".inc", d).checked) return;
        d.querySelectorAll(".tn").forEach(inp => inp.value.split(",").forEach(raw => {
            const name = raw.trim().replace(/\s+/g, " ").slice(0, 30);
            if (!name || seen.has(name.toLowerCase())) return;
            seen.add(name.toLowerCase());
            const row = document.createElement("div");
            row.className = "subj";
            const lab = document.createElement("label");
            lab.textContent = name + ": ";
            const box = document.createElement("input");
            box.type = "text"; box.className = "av"; box.maxLength = 80;
            box.dataset.t = name; box.placeholder = "All";
            box.value = old[name.toLowerCase()] || "All";
            row.append(lab, box);
            list.appendChild(row);
        }));
    });
    if (!seen.size) list.textContent = "No teacher names found yet.";
}

function collect() {
    const cfg = { levels: [], avail: {} };
    document.querySelectorAll(".av").forEach(i => { cfg.avail[i.dataset.t] = i.value; });
    document.querySelectorAll(".level:not(#availBox)").forEach(d => cfg.levels.push({
        name: d.dataset.level,
        include: $(".inc", d).checked,
        days: $(".days", d).value, periods: $(".periods", d).value, maxDay: $(".maxDay", d).value,
        built: !!$(".subj", d),
        sections: [...d.querySelectorAll(".sec")].map(i => [i.dataset.g, i.value]),
        subjects: [...d.querySelectorAll(".subj")].map(r => ({
            name: $(".sn", r).value, per_week: $(".sp", r).value,
            nteach: $(".st", r).value, teachers: $(".tn", r).value
        }))
    }));
    $("#cfg").value = JSON.stringify(cfg);
}

async function exportXlsx(json) {
    if (typeof ExcelJS === "undefined") { alert("Excel library failed to load. Check your internet connection and reload."); return; }
    const wb = new ExcelJS.Workbook();
    const thin = { style: "thin", color: { argb: "FF999999" } };
    const paint = (c, fill, bold, white, size) => {
        c.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF" + fill } };
        c.font = { bold, size: size || 11, color: { argb: white ? "FFFFFFFF" : "FF222222" } };
        c.alignment = { horizontal: "center", vertical: "middle", wrapText: true };
        c.border = { top: thin, left: thin, bottom: thin, right: thin };
    };
    for (const [title, blocks] of Object.entries(JSON.parse(json))) {
        const ws = wb.addWorksheet(title);
        ws.columns = [{ width: 14 }, ...Array.from({ length: 12 }, () => ({ width: 26 }))];
        for (const b of blocks) {
            const t = ws.addRow([b.name]);
            ws.mergeCells(t.number, 1, t.number, b.header.length);
            paint(t.getCell(1), b.color, true, true, 14);
            ws.addRow(b.header).eachCell(c => paint(c, "263238", true, true));
            for (const row of b.rows) {
                const r = ws.addRow(row.map(c => c[0]));
                row.forEach((c, i) => paint(r.getCell(i + 1), c[1], i === 0, i === 0));
            }
            ws.addRow([]);
        }
    }
    const buf = await wb.xlsx.writeBuffer();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([buf], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
    a.download = "School_Timetables.xlsx";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

buildLevels();
$("#loadTeachers").onclick = loadTeachers;

const showApp = on => { $("#guide").hidden = on; $("#app").hidden = !on; window.scrollTo(0, 0); };
$("#startBtn").onclick = () => showApp(true);
$("#helpBtn").onclick = () => showApp(false);