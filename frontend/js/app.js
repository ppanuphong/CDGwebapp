/* จุดเริ่มต้นแอป: ประกอบ Store + MapView + Alerts + UI เข้าด้วยกัน */
(function () {
  const U = window.Utils;
  const { $ } = U;

  // ตำแหน่งอัปเดตถี่มาก (โดยเฉพาะโหมดจำลอง) จึงหน่วงการวาดรายการไว้
  let lastListRender = 0;
  const LIST_RENDER_MS = 2000;

  function boot() {
    window.Store.load();
    window.MapView.init('map');
    window.UI.bind();
    window.UI.renderList();
    window.UI.syncStatusButtons();

    wireStore();
    wireAlerts();
    wireMapControls();
    wireRisk();
    wireModeSwitch();
    window.Forecast.init();
    window.ModelInfo.init();

    window.MapView.onMarkerClick = (id) => {
      window.Store.select(id);
      const r = window.Store.state.reports.find((x) => x.id === id);
      if (r) window.MapView.flyToReport(r, { zoom: Math.max(window.MapView.instance.getZoom(), 16.5) });
    };

    window.MapView.onReady(() => {
      window.MapView.refreshHazards();
      window.MapView.onRiskClick(showRiskExplanation);
      window.UI.toast('ลากด้วยสองนิ้ว (หรือกดขวาแล้วลาก) เพื่อหมุนและเอียงแผนที่');
      connectRiskModel();
    });

    // แผงจุดเสี่ยงข้างหน้าเดินตลอดเวลา คำนวณระยะใหม่เองแม้ตำแหน่งยังไม่เปลี่ยน
    window.HUD.start();

    // อัปเดตเวลา "กี่นาทีที่แล้ว" และล้างรายงานหมดอายุ
    setInterval(() => {
      window.Store.prune();
      window.UI.renderList();
    }, 60 * 1000);
  }

  /* ---------- เชื่อม Store กับหน้าจอ ---------- */

  function wireStore() {
    window.Store.subscribe((state, reason) => {
      if (reason === 'filter') window.UI.syncFilters();

      if (reason !== 'position') {
        window.MapView.refreshHazards();
        window.UI.renderList();
        window.UI.renderDetail();
      }

      if (reason === 'position') {
        window.MapView.setUserPuck(state.userPosition, state.userHeading);
        if (state.following) window.MapView.followUser(state.userPosition, state.userHeading);
        window.Alerts.check(state.userPosition, state.userHeading);
        if (Date.now() - lastListRender > LIST_RENDER_MS) {
          lastListRender = Date.now();
          window.UI.renderList();
        }
      }

      // รายงานเปลี่ยน = รายการจุดเสี่ยงสำรองที่ HUD ใช้ต้องถูกดึงใหม่
      if (reason === 'add' || reason === 'remove' || reason === 'filter' || reason === 'reset') {
        window.HUD.invalidate();
      }

      if (reason === 'following' || reason === 'simulating') {
        window.UI.syncStatusButtons();
      }
      if (reason === 'following' || reason === 'position') updateRecenterButton();
    });
  }

  /** ปุ่ม "กลับไปที่รถ" โผล่เฉพาะตอนที่ผู้ใช้เลื่อนแผนที่ออกไปดูที่อื่น */
  function updateRecenterButton() {
    const btn = $('#btnRecenter');
    if (!btn) return;
    const state = window.Store.state;
    btn.hidden = !state.userPosition || state.following;
  }

  /* ---------- เชื่อมระบบเตือน ---------- */

  function wireAlerts() {
    window.Alerts.onAlert = (item) => {
      window.UI.showAlert(item);
      window.UI.toast(`${item.def.icon} ${item.message}`, 'warn');
    };
    window.Alerts.onNearbyChange = (list) => window.UI.setNearby(list);

    $('#btnTrack').addEventListener('click', () => {
      window.Alerts.ensureAudio();
      if (window.Alerts.isTracking) {
        window.Alerts.stopTracking();
        window.Store.setFollowing(false);
        window.UI.syncStatusButtons();
        window.UI.toast('หยุดติดตามตำแหน่งแล้ว');
        return;
      }
      window.Alerts.startTracking((msg) => {
        window.UI.toast(msg, 'warn');
        window.UI.syncStatusButtons();
      });
      window.Store.setFollowing(true);
      window.UI.syncStatusButtons();
      window.UI.toast('กำลังขอตำแหน่งจากอุปกรณ์…');
    });

    $('#btnSim').addEventListener('click', () => {
      window.Alerts.ensureAudio();
      const running = window.Alerts.toggleSimulation();
      window.Store.setFollowing(running);
      window.UI.syncStatusButtons();
      window.UI.toast(running ? 'เริ่มจำลองการขับตามเส้นทางสาธิต' : 'หยุดจำลองการขับแล้ว');
    });
  }

  /* ---------- จุดเสี่ยงจากโมเดล AI ---------- */

  let riskFetchTimer = null;
  let riskFetching = false;

  /** ตรวจว่า backend เปิดอยู่ไหม แล้วอัปเดตป้ายสถานะบนแถบบน */
  async function connectRiskModel() {
    const label = $('#aiStatusText');
    const pill = $('#aiStatus');

    const online = await window.RiskAPI.checkHealth();

    if (online) {
      const info = window.RiskAPI.info || {};
      const auc = info.roc_auc ? ` · AUC ${info.roc_auc.toFixed(2)}` : '';
      label.textContent = `เชื่อมต่อแล้ว${auc}`;
      pill.classList.add('pill--online');
      pill.title = `โมเดล ${info.algorithm || '-'} · ${(info.n_points || 0).toLocaleString()} จุดถนน`;
      fetchRiskForViewport();
    } else {
      label.textContent = 'ไม่ได้เชื่อมต่อ';
      pill.title =
        'ยังไม่ได้เปิด backend — เว็บใช้งานได้ตามปกติ แต่จะไม่มีจุดเสี่ยงจากโมเดล\n' +
        'เปิดด้วยคำสั่ง: make api';
    }
  }

  /** ดึงจุดเสี่ยงของกรอบแผนที่ที่กำลังมองอยู่
   *
   * ส่งต่อให้ Forecast จัดการ เพราะที่นั่นเป็นเจ้าของพารามิเตอร์สถานการณ์
   * (ฝน ทัศนวิสัย เวลา) ทำให้จุดบนแผนที่กับตัวเลขในแผงคำนวณจากชุดเดียวกันเสมอ
   */
  async function fetchRiskForViewport() {
    if (!window.RiskAPI.isOnline || riskFetching) return;
    const map = window.MapView.instance;
    if (!map) return;

    // ซูมออกไกลเกินไปจะได้จุดทั้งประเทศซึ่งหนักเกินจำเป็น
    if (map.getZoom() < 6) {
      window.MapView.setRiskPoints([]);
      return;
    }

    riskFetching = true;
    try {
      await window.Forecast.refresh();
    } finally {
      riskFetching = false;
    }
  }

  function wireRisk() {
    const map = window.MapView.instance;
    if (!map) return;

    // ผู้ใช้เลื่อนแผนที่ไปพื้นที่ใหม่ = ขอจุดเสี่ยงของพื้นที่นั้น
    // หน่วงไว้เล็กน้อยเพื่อไม่ให้ยิงคำขอรัวระหว่างที่มือยังลากอยู่
    map.on('moveend', () => {
      clearTimeout(riskFetchTimer);
      riskFetchTimer = setTimeout(fetchRiskForViewport, 400);
    });

    $('#btnRecenter').addEventListener('click', () => {
      const pos = window.Store.state.userPosition;
      if (!pos) return;
      window.Store.setFollowing(true);
      window.MapView.followUser(pos, window.Store.state.userHeading);
    });
  }

  /* ---------- สลับหัวข้อที่จะดู ---------- */

  function wireModeSwitch() {
    const buttons = U.$$('#modeSwitch button');

    buttons.forEach((btn) => {
      btn.addEventListener('click', () => {
        const mode = btn.dataset.mode;
        buttons.forEach((b) => b.classList.toggle('is-active', b === btn));

        $('#panelReports').hidden = mode !== 'reports';
        $('#panelForecast').hidden = mode !== 'forecast';
        $('#panelModel').hidden = mode !== 'model';

        // ทั้งโหมดจุดเสี่ยงและโหมดโมเดลต่างสนใจข้อมูลจากโมเดลเป็นหลัก
        const riskFocused = mode !== 'reports';
        document.body.classList.toggle('mode-forecast', riskFocused);

        // ซ่อนหมุดรายงานเพื่อให้เห็นจุดเสี่ยงจากโมเดลชัด ๆ
        window.MapView.setReportsVisible(!riskFocused);
        window.MapView.setRiskEmphasis(riskFocused);
        window.Forecast.setActive(mode === 'forecast');

        if (mode === 'model') window.ModelInfo.refresh();

        if (riskFocused && !window.RiskAPI.isOnline) {
          window.UI.toast('ยังไม่ได้เชื่อมต่อโมเดล — เปิดเซิร์ฟเวอร์ด้วย make web', 'warn');
        }
      });
    });
  }

  /** คลิกจุดเสี่ยงจากโมเดล -> ขอเหตุผลจาก SHAP มาแสดง */
  async function showRiskExplanation(props) {
    return explainRiskPoint(props.point_id);
  }

  /** ขอคำอธิบายของจุดเสี่ยงหนึ่งจุดแล้วแสดงเป็นการ์ด */
  async function explainRiskPoint(pointId) {
    window.UI.toast('กำลังขอเหตุผลจากโมเดล…');
    // ส่งสถานการณ์ที่กำลังจำลองไปด้วย เหตุผลจะได้ตรงกับคะแนนที่เห็นบนแผนที่
    const data = await window.RiskAPI.explain(pointId, window.Forecast.params());

    if (!data) {
      window.UI.toast('ขอเหตุผลไม่สำเร็จ ลองใหม่อีกครั้ง', 'warn');
      return;
    }

    const reasons = (data.factors || [])
      .map((f) => `${f.label}${f.value_text ? ' (' + f.value_text + ')' : ''}`)
      .join(' · ');

    window.UI.showRiskCard({
      title: data.road_name || 'จุดเสี่ยงจากโมเดล',
      province: data.province,
      score: data.score,
      levelLabel: data.level_label,
      color: data.color,
      probability: data.probability,
      dayContext: data.day_context,
      reasons: reasons || 'ไม่มีปัจจัยใดดันคะแนนขึ้นชัดเจน',
      factors: data.factors || [],
    });
  }

  /* ---------- ปุ่มควบคุมแผนที่ ---------- */

  function wireMapControls() {
    $('#btnCompass').addEventListener('click', () => window.MapView.resetNorth());
    $('#btn3D').addEventListener('click', () => window.MapView.toggle3D());
    $('#btnZoomIn').addEventListener('click', () => window.MapView.zoomBy(1));
    $('#btnZoomOut').addEventListener('click', () => window.MapView.zoomBy(-1));

    $('#btnLayers').addEventListener('click', (e) => {
      const next = window.MapView.getStyleMode() === 'vector' ? 'satellite' : 'vector';
      window.MapView.setStyleMode(next);
      e.currentTarget.classList.toggle('is-active', next === 'satellite');
      window.UI.toast(next === 'satellite' ? 'มุมมองดาวเทียม' : 'มุมมองแผนที่ 3 มิติ');
    });

    $('#btnLocate').addEventListener('click', () => {
      const pos = window.Store.state.userPosition;
      if (!pos) {
        window.UI.toast('ยังไม่ทราบตำแหน่ง — กด “เริ่มติดตามตำแหน่ง” ก่อน', 'warn');
        return;
      }
      window.Store.setFollowing(true);
      window.MapView.followUser(pos, window.Store.state.userHeading);
    });
  }

  // เปิดเผยเฉพาะสิ่งที่โมดูลอื่นต้องเรียกจริง ๆ (แผงพยากรณ์เรียกขอคำอธิบายรายจุด)
  window.App = { explainRiskPoint, fetchRiskForViewport };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
