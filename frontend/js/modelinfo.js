/* แท็บ "คุณภาพโมเดล" — ส่วนสุดท้ายของ dashboard ที่ยกเข้ามาไว้ในเว็บ
 *
 * แสดงสิ่งที่เดิมต้องเปิด Streamlit อีกพอร์ตถึงจะเห็น
 *   - ตัวชี้วัดคุณภาพโมเดล พร้อมคำอธิบายว่าเลขแต่ละตัวอ่านอย่างไร
 *   - กราฟ SHAP และกราฟปรับเทียบที่สร้างไว้ตอนเทรน (เสิร์ฟจาก /plots)
 *   - ตารางจุดเสี่ยงในกรอบแผนที่ พร้อมดาวน์โหลดเป็น CSV
 */
window.ModelInfo = (function () {
  const U = window.Utils;
  const { $, escapeHtml } = U;

  let loaded = false;

  /* ---------- ตัวชี้วัด ---------- */

  function metricCard(label, value, hint) {
    return `
      <div class="mi-metric">
        <span class="mi-metric__label">${escapeHtml(label)}</span>
        <strong class="mi-metric__value">${escapeHtml(String(value))}</strong>
        <span class="mi-metric__hint">${escapeHtml(hint)}</span>
      </div>`;
  }

  function renderMetrics(m) {
    const box = $('#miMetrics');
    if (!m) {
      box.innerHTML = `
        <div class="mi-empty">
          ยังไม่ได้เชื่อมต่อโมเดล<br />
          เปิดเซิร์ฟเวอร์ด้วย <code>make web</code> แล้วรีเฟรชหน้านี้
        </div>`;
      return;
    }

    const pct = (v) => (v == null ? '—' : (v * 100).toFixed(1) + '%');
    const num = (v, d = 3) => (v == null ? '—' : Number(v).toFixed(d));

    let html =
      metricCard('ROC-AUC', num(m.roc_auc), 'แยกเสี่ยง/ไม่เสี่ยงได้ดีแค่ไหน (0.5 = เดาสุ่ม)') +
      metricCard('PR-AUC', num(m.pr_auc), 'เชื่อถือได้กว่าเมื่อข้อมูลไม่สมดุล') +
      metricCard('Brier', num(m.brier), 'ยิ่งต่ำ ความน่าจะเป็นยิ่งตรงความจริง') +
      metricCard('Lift', (m.lift ?? '—') + ' เท่า', 'แม่นกว่าการสุ่มเตือนกี่เท่า');

    // เพดานทางทฤษฎีมีเฉพาะตอนที่ข้อมูลรู้ความน่าจะเป็นจริง
    if (m.auc_ceiling != null) {
      html += metricCard(
        'เพดานของข้อมูล',
        num(m.auc_ceiling),
        `AUC สูงสุดที่เป็นไปได้ · โมเดลห่างอยู่ ${num(m.auc_gap_to_ceiling)}`
      );
    }

    html +=
      metricCard('Precision', pct(m.precision), 'ในกลุ่มที่เตือน เกิดจริงกี่ %') +
      metricCard('Recall', pct(m.recall), 'ของที่เกิดจริง จับได้กี่ %') +
      metricCard('อัตราการเกิดจริง', pct(m.positive_rate), 'สัดส่วนแถวที่เกิดอุบัติเหตุ');

    box.innerHTML = html;

    // คำอธิบายบริบท เพื่อไม่ให้อ่าน accuracy ผิด
    const cm = m.confusion_matrix || {};
    $('#miContext').innerHTML = `
      <p>
        วัดบนชุดทดสอบ ${(m.n_samples || 0).toLocaleString()} แถว ที่แบ่งตาม
        <b>${escapeHtml(m.group_split_by || '-')}</b> — โมเดลไม่เคยเห็นพื้นที่เหล่านี้ตอนเทรน
        ใช้อัลกอริทึม <b>${escapeHtml(m.algorithm || '-')}</b> กับ ${m.n_features || 0} ฟีเจอร์
      </p>
      <p class="mi-warn">
        อย่าดู accuracy อย่างเดียว ข้อมูลไม่สมดุลมาก (เกิดจริงแค่ ${pct(m.positive_rate)})
        ทายว่า "ไม่เกิด" ทุกแถวก็ได้ accuracy สูงแล้ว จึงต้องดู AUC และ PR-AUC ควบคู่
      </p>
      <div class="mi-cm">
        <div><span>ทายถูกว่าไม่เกิด</span><b>${(cm.tn || 0).toLocaleString()}</b></div>
        <div><span>ทายผิดว่าเกิด</span><b>${(cm.fp || 0).toLocaleString()}</b></div>
        <div><span>พลาดของจริง</span><b>${(cm.fn || 0).toLocaleString()}</b></div>
        <div><span>จับของจริงได้</span><b>${(cm.tp || 0).toLocaleString()}</b></div>
      </div>`;
  }

  /* ---------- กราฟจากตอนเทรน ---------- */

  function renderPlots() {
    const base = window.RiskAPI.baseUrl || '';
    const plots = [
      ['shap_importance.png', 'อันดับความสำคัญของแต่ละปัจจัยโดยรวม'],
      ['shap_beeswarm.png', 'ทิศทางและขนาดของผลกระทบรายตัวอย่าง'],
      ['calibration.png', 'ความน่าจะเป็นที่ทำนายตรงกับความจริงแค่ไหน'],
    ];

    $('#miPlots').innerHTML = plots
      .map(
        ([file, caption]) => `
        <figure class="mi-figure">
          <img src="${base}/plots/${file}" alt="${escapeHtml(caption)}" loading="lazy"
               onerror="this.closest('figure').remove()" />
          <figcaption>${escapeHtml(caption)}</figcaption>
        </figure>`
      )
      .join('');
  }

  /* ---------- ตารางจุดเสี่ยง + ดาวน์โหลด CSV ---------- */

  function renderTable(points) {
    const box = $('#miTable');
    if (!points || !points.length) {
      box.innerHTML = '<div class="mi-empty">ไม่มีจุดในกรอบแผนที่ปัจจุบัน</div>';
      return;
    }

    const rows = [...points]
      .sort((a, b) => b.score - a.score)
      .slice(0, 50)
      .map(
        (p) => `
        <tr>
          <td><span class="mi-dot" style="background:${p.color}"></span>${Math.round(p.score)}</td>
          <td>${escapeHtml(p.road_name || '—')}</td>
          <td>${escapeHtml(p.province || '—')}</td>
          <td>${(p.probability * 100).toFixed(2)}%</td>
        </tr>`
      )
      .join('');

    box.innerHTML = `
      <table class="mi-table">
        <thead><tr><th>คะแนน</th><th>ถนน</th><th>จังหวัด</th><th>โอกาสเกิด</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
  }

  /** สร้างไฟล์ CSV จากข้อมูลที่แสดงอยู่แล้วให้ดาวน์โหลด */
  function downloadCsv(points) {
    if (!points || !points.length) {
      window.UI.toast('ยังไม่มีข้อมูลให้ดาวน์โหลด', 'warn');
      return;
    }

    const header = ['point_id', 'road_name', 'province', 'lat', 'lon', 'score', 'level', 'probability'];
    const escape = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const lines = [
      header.join(','),
      ...points.map((p) =>
        [p.point_id, p.road_name, p.province, p.lat, p.lon, p.score, p.level_label, p.probability]
          .map(escape)
          .join(',')
      ),
    ];

    // BOM ข้างหน้าเพื่อให้ Excel เปิดภาษาไทยไม่เป็นตัวขยะ
    const blob = new Blob(['﻿' + lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `risk_points_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    window.UI.toast(`ดาวน์โหลด ${points.length} จุดแล้ว`);
  }

  /* ---------- วงจรชีวิต ---------- */

  /** โหลดเนื้อหาแท็บ (ตัวชี้วัดกับกราฟโหลดครั้งเดียวพอ เพราะไม่เปลี่ยนจนกว่าจะเทรนใหม่) */
  async function refresh() {
    if (!loaded) {
      renderMetrics(await window.RiskAPI.metrics());
      renderPlots();
      loaded = true;
    }
    renderTable(window.Forecast.lastPoints());
  }

  function init() {
    $('#miCsv').addEventListener('click', () => downloadCsv(window.Forecast.lastPoints()));
  }

  return { init, refresh };
})();
