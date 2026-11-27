// UI for the reference-analysis to original-series workflow.
(function () {
  const previousRenderDetail = window.renderDetail;
  window.renderDetail = function () {
    previousRenderDetail();
    if (!selectedProject || selectedProject.workflow_type !== 'original_creation') return;
    const root = document.getElementById('projectDetail');
    if (!root || document.getElementById('storyStudio')) return;
    root.insertAdjacentHTML('beforeend', `
      <section id="storyStudio" class="card wide">
        <h3>Studio sáng tác series nguyên bản</h3>
        <p class="small muted">Video ở đây chỉ dùng để phân tích mô-típ và nhịp kể. Hệ thống không đưa hình, tiếng hay lời thoại phim tham khảo vào bản dựng mới.</p>
        <label>Chọn các tập video tham khảo (tối đa 20 tập, mỗi tập theo giới hạn tải lên)</label>
        <input id="referenceVideos" type="file" multiple accept="video/mp4,video/x-matroska,video/quicktime,video/webm,video/*">
        <div class="row">
          <div><label>Bối cảnh mong muốn</label><input id="storySetting" value="Các địa điểm đẹp tại Việt Nam"></div>
          <div><label>Yêu cầu thêm</label><input id="storyDirection" placeholder="Ví dụ: tình cảm gia đình, bí ẩn, hài nhẹ"></div>
        </div>
        <button class="secondary" onclick="uploadReferenceVideos(${selectedProject.id})">Lưu video tham khảo</button>
        <button class="primary" onclick="analyzeReferenceVideos(${selectedProject.id})">Phân tích và tạo hồ sơ series mới</button>
        <div id="storyStatus" class="notice">Tách riêng video tham khảo và tài sản dùng để dựng video mới.</div>
        <label>Hồ sơ series do AI đề xuất — hãy đọc và biên tập</label>
        <textarea id="seriesBrief" style="min-height:240px" placeholder="Hồ sơ series sẽ xuất hiện sau khi phân tích hoàn tất."></textarea>
        <button class="secondary" onclick="loadSeriesBrief(${selectedProject.id})">Tải hồ sơ series</button>
        <button class="secondary" onclick="saveSeriesBrief(${selectedProject.id})">Lưu phần biên tập hồ sơ</button>
        <div class="row">
          <div><label>Số tập cần viết</label><input id="storyEpisodeNumber" type="number" min="1" max="100" value="1"></div>
          <div><label>Ghi chú riêng cho tập</label><input id="storyEpisodeDirection" placeholder="Điều bạn muốn tập này nhấn mạnh"></div>
        </div>
        <button class="primary" onclick="writeOriginalEpisode(${selectedProject.id})">Viết kịch bản tập</button>
        <p class="small muted">Sau khi có kịch bản, dùng phần tài sản Pipeline B bên dưới để tải ảnh/âm thanh bạn có quyền sử dụng, tạo giọng đọc và dựng bản nháp. Phiên bản hiện tại chưa tự tạo footage video AI hoặc giọng riêng cho từng nhân vật.</p>
        <h3>Dây chuyền tự động 5 agent</h3>
        <p class="small muted">Trước khi chạy, hãy tải ảnh bối cảnh Việt Nam vào Tài sản Pipeline B và cấu hình Piper. Agent 4 dùng một giọng Việt hiện được cấu hình trong ứng dụng.</p>
        <button class="primary" onclick="runFiveAgents(${selectedProject.id})">🚀 Chạy 5 agent lần lượt</button>
        <div id="productionProgress" class="notice">Agent 1 phân tích → Agent 2 viết mới → Agent 3 chia cảnh → Agent 4 lồng tiếng/dựng → Agent 5 kiểm duyệt.</div>
        <div id="productionPreview"></div>
      </section>`);
    const latestProduction = (selectedProject.jobs || []).filter(job => job.job_type === 'series_production').sort((a, b) => b.id - a.id)[0];
    if (latestProduction) restoreProduction(selectedProject.id, latestProduction.id);
  };

  const activeWatches = new Set();
  function paintProduction(jobId, state) {
    const progress = document.getElementById('productionProgress');
    if (progress) progress.innerHTML = state.stages.map(stage => `<div class="notice">${stage.status === 'completed' ? '✓' : stage.status === 'running' ? '⏳' : stage.status === 'failed' ? '⚠' : '○'} ${esc(stage.name)} · ${esc(stage.status)} — ${esc(stage.message)}</div>`).join('');
    if (state.status === 'completed') {
      const preview = document.getElementById('productionPreview');
      if (preview) preview.innerHTML = `<video controls style="width:100%;max-height:520px" src="/api/jobs/${jobId}/preview"></video><p><a class="primary" href="/api/jobs/${jobId}/download">Tải video nháp</a></p><div class="notice">Hãy xem video, kiểm tra báo cáo kiểm duyệt và xác nhận quyền tài sản trước khi duyệt cuối.</div>`;
    }
  }

  async function watchProduction(projectId, jobId) {
    if (activeWatches.has(jobId)) return;
    activeWatches.add(jobId);
    try {
      for (let i = 0; i < 3600; i++) {
        const state = await api(`/api/jobs/${jobId}/pipeline`);
        paintProduction(jobId, state);
        if (state.status === 'completed' || state.status === 'failed') return;
        await new Promise(resolve => setTimeout(resolve, 3000));
      }
    } catch (error) {
      const progress = document.getElementById('productionProgress');
      if (progress) progress.textContent = error.message;
    } finally { activeWatches.delete(jobId); }
  }

  async function restoreProduction(projectId, jobId) {
    try {
      const state = await api(`/api/jobs/${jobId}/pipeline`);
      paintProduction(jobId, state);
      if (state.status === 'running' || state.status === 'queued') watchProduction(projectId, jobId);
    } catch (_) {}
  }

  async function pollJob(projectId, jobId, label) {
    for (let i = 0; i < 360; i++) {
      await new Promise(resolve => setTimeout(resolve, 3000));
      try {
        const job = await api(`/api/jobs/${jobId}`);
        const status = document.getElementById('storyStatus');
        if (status) status.textContent = `${label}: ${job.status} — ${job.message}${job.error ? ` (${job.error})` : ''}`;
        if (job.status === 'completed' || job.status === 'failed') {
          selectedProject = await api(`/api/projects/${projectId}`);
          renderDetail();
          if (job.status === 'completed' && label.includes('Hồ sơ')) loadSeriesBrief(projectId);
          return;
        }
      } catch (_) { return; }
    }
  }

  window.uploadReferenceVideos = async function (id) {
    const input = document.getElementById('referenceVideos');
    if (!input.files.length) return alert('Hãy chọn video tham khảo trước.');
    const body = new FormData();
    [...input.files].forEach(file => body.append('files', file));
    try {
      const result = await api(`/api/projects/${id}/inspiration/videos`, { method: 'POST', body });
      document.getElementById('storyStatus').textContent = result.message;
      input.value = '';
    } catch (error) { alert(error.message); }
  };

  window.analyzeReferenceVideos = async function (id) {
    try {
      const job = await api(`/api/projects/${id}/inspiration/analyze`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ setting: document.getElementById('storySetting').value, direction: document.getElementById('storyDirection').value })
      });
      pollJob(id, job.id, 'Hồ sơ series');
    } catch (error) { alert(error.message); }
  };

  window.loadSeriesBrief = async function (id) {
    try {
      const result = await api(`/api/projects/${id}/inspiration/brief`);
      document.getElementById('seriesBrief').value = result.content;
    } catch (error) { alert(error.message); }
  };

  window.saveSeriesBrief = async function (id) {
    try {
      const result = await api(`/api/projects/${id}/inspiration/brief`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: document.getElementById('seriesBrief').value })
      });
      document.getElementById('storyStatus').textContent = result.message;
    } catch (error) { alert(error.message); }
  };

  window.writeOriginalEpisode = async function (id) {
    try {
      const job = await api(`/api/projects/${id}/inspiration/episode`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ episode_number: document.getElementById('storyEpisodeNumber').value, direction: document.getElementById('storyEpisodeDirection').value })
      });
      pollJob(id, job.id, 'Kịch bản tập');
    } catch (error) { alert(error.message); }
  };

  window.runFiveAgents = async function (id) {
    const progress = document.getElementById('productionProgress');
    document.getElementById('productionPreview').replaceChildren();
    try {
      const job = await api(`/api/projects/${id}/production/start`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ setting: document.getElementById('storySetting').value, direction: [document.getElementById('storyDirection').value, document.getElementById('storyEpisodeDirection').value].filter(Boolean).join(' | '), episode_number: document.getElementById('storyEpisodeNumber').value })
      });
      progress.textContent = `Đã tạo quy trình #${job.id}. Các agent đang chạy lần lượt.`;
      watchProduction(id, job.id);
    } catch (error) { progress.textContent = error.message; }
  };
})();
