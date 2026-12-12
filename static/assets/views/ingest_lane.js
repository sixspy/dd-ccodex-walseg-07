window.WalsegIngestLane = {
  name: "WalsegIngestLane",
  props: { volumes: Array, selectedVol: String, lastJob: Object },
  emits: ["ingested"],
  data() { return { sourceName: "", strictCrc: true, busy: false, message: "", rejected: null }; },
  methods: {
    async submit(ev) {
      const file = this.$refs.file.files[0];
      if (!file) { this.message = "请选择段文件"; return; }
      const fd = new FormData();
      fd.append("vol_key", this.selectedVol);
      fd.append("source_name", this.sourceName || file.name);
      fd.append("strict_crc", this.strictCrc ? "true" : "false");
      fd.append("file", file);
      this.busy = true;
      this.message = "";
      this.rejected = null;
      try {
        const res = await fetch("/api/ingest/upload", { method: "POST", body: fd, credentials: "include" });
        const data = await res.json();
        if (!data.ok) { this.message = data.message || "投喂失败"; return; }
        const o = data.outcome;
        this.message = "作业 " + o.job_key + " 完成";
        if (o.conflict_pages > 0) {
          this.rejected = o;
          this.message = "作业 " + o.job_key + " 已裁定：同序冲突 " + o.conflict_pages + " 页硬拒进隔离廊";
        }
        this.$emit("ingested", o);
      } finally { this.busy = false; }
    },
    stateLabel(o) {
      if (!o) return "";
      const map = {
        formal: "首达转正（先到先占）",
        rejected_conflict: "冲突硬拒 · 未进正式卷",
        replay_only: "同头重投 · 不增账",
        none: "无有效页",
      };
      return map[o.write_state] || o.write_state;
    },
  },
  template: `
  <section class="panel">
    <h2>字节投喂</h2>
    <p class="muted">仅接受页长整数倍的原始段；CRC 严检开启时畸形页进入隔离廊。</p>
    <p class="muted">写入口径：同逻辑序号（epoch, lsn）只许一枚正式页头——先到先占，后到互斥页头硬拒进隔离廊，绝不双写。</p>
    <div class="form-row">
      <label>源名<input v-model="sourceName" placeholder="如 seg-demo-a"/></label>
      <label>严检 CRC<input type="checkbox" v-model="strictCrc"/></label>
      <label>段文件<input type="file" ref="file"/></label>
      <button class="btn" :disabled="busy" @click="submit">开始投喂</button>
    </div>
    <p v-if="message" :class="rejected ? 'tag-bad' : 'muted'">{{ message }}</p>
    <div v-if="lastJob" class="muted">
      最近：{{ lastJob.job_key }} · 好页 {{ lastJob.good_pages }} / 坏页 {{ lastJob.bad_pages }}
      · 冲突 {{ lastJob.conflict_pages }}
      · 裁定 <span :class="lastJob.write_state === 'formal' ? 'tag-ok' : (lastJob.write_state === 'rejected_conflict' ? 'tag-bad' : 'tag-warn')">{{ stateLabel(lastJob) }}</span>
      · 正式头 {{ lastJob.formal_heads }} · 用量 {{ lastJob.used_pages }} 页
    </div>
    <ul class="muted" style="margin-top:10px;padding-left:18px">
      <li>段文件须为 512 字节整数倍，否则上传直接被拒。</li>
      <li>同一 LSN 两路并发投喂互斥载荷时，两路都会收到回执，但只有一路写入正式段卷。</li>
      <li>落选页头保留在隔离廊，错误码 DUAL_HEAD_LSN，可追溯至作业行。</li>
    </ul>
  </section>`
};
