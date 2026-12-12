window.WalsegDecodeBench = {
  name: "WalsegDecodeBench",
  props: { faults: Array },
  data() { return { pages: [], busy: false }; },
  methods: {
    async preview() {
      const file = this.$refs.sample.files[0];
      if (!file) return;
      const fd = new FormData(); fd.append("file", file);
      this.busy = true;
      try {
        const res = await fetch("/api/decode/preview", { method: "POST", body: fd, credentials: "include" });
        const data = await res.json();
        this.pages = data.pages || [];
      } finally { this.busy = false; }
    }
  },
  template: `
  <section class="panel">
    <h2>解码预览与页型故障表</h2>
    <div class="form-row">
      <label>样本页文件<input type="file" ref="sample"/></label>
      <button class="btn" :disabled="busy" @click="preview">扫页预览</button>
    </div>
    <div class="grid-two">
      <div>
        <h3 class="muted">扫页结果</h3>
        <div v-for="p in pages" :key="p.index" class="theme-line-2" style="margin-bottom:8px">
          <span :class="p.ok ? 'tag-ok' : 'tag-bad'">#{{ p.index }}</span>
          <span v-if="p.ok"> LSN {{ p.lsn }} · 记录 {{ p.records.length }}</span>
          <span v-else> {{ p.error_code }}</span>
        </div>
      </div>
      <div>
        <h3 class="muted">页型故障表（0xa7 已接线）</h3>
        <div class="fault-grid">
          <div v-for="f in faults" :key="f.slug" class="fault-card">
            <strong>{{ f.cut_id }}. {{ f.title }}</strong><br/>
            <span class="muted">页型 0x{{ f.page_type.toString(16) }} · {{ f.wired ? '已接' : '空桩' }}</span>
            <div v-if="f.wired && f.policy" class="tag-ok">口径：先到先占 · 后到硬拒</div>
          </div>
        </div>
      </div>
    </div>
    <p class="muted">扫页预览不上账，仅供值班对照 TLV 偏移与错误码。</p>
    <p class="muted">同逻辑序号双头样本扫描时两页均可解码通过；谁进正式段卷由投喂侧写锁裁定，解码面只做页级畸形曝光。</p>
  </section>`
};
