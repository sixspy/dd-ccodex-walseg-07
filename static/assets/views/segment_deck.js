window.WalsegSegmentDeck = {
  name: "WalsegSegmentDeck",
  props: { volumes: Array, segments: Array, heads: Array, consistency: Object, selectedVol: String },
  emits: ["select-vol"],
  computed: {
    vol() { return this.volumes.find(v => v.vol_key === this.selectedVol) || null; },
    expectedUsed() { return this.vol ? (this.vol.baseline_pages || 0) + (this.heads ? this.heads.length : 0) : 0; },
    accountingOk() { return this.vol ? this.vol.used_pages === this.expectedUsed : true; },
  },
  template: `
  <section class="panel">
    <h2>段卷与段文件</h2>
    <p class="muted">512 字节页为最小寻址单位；每个逻辑序号仅允许一枚正式页头，后到冲突头硬拒并进隔离廊。</p>
    <div class="form-row">
      <label>段卷
        <select :value="selectedVol" @change="$emit('select-vol', $event.target.value)">
          <option v-for="v in volumes" :key="v.vol_key" :value="v.vol_key">{{ v.vol_key }} · 分片 {{ v.shard_id }}</option>
        </select>
      </label>
    </div>
    <div v-if="vol" class="theme-line-2" style="margin-bottom:12px">
      <span :class="accountingOk ? 'tag-ok' : 'tag-bad'">
        账实：used_pages {{ vol.used_pages }} = 基线 {{ vol.baseline_pages || 0 }} + 正式头 {{ heads.length }}
      </span>
      <span class="muted"> · 写入口径：同序双头争用禁双写正式卷（先到先占）</span>
    </div>
    <h3 class="muted">正式页头台账（序号独占）</h3>
    <table v-if="heads.length">
      <thead><tr><th>LSN</th><th>epoch</th><th>段号</th><th>页型</th><th>归属作业</th><th>来源</th><th>页指纹</th></tr></thead>
      <tbody>
        <tr v-for="h in heads" :key="h.lsn">
          <td>{{ h.lsn }}</td><td>{{ h.epoch }}</td><td>{{ h.seg_no }}</td>
          <td>0x{{ h.page_type.toString(16) }}</td><td>{{ h.owner_job_id || '—' }}</td>
          <td>{{ h.source === 'seed' ? '种子' : h.source }}</td>
          <td><code>{{ (h.page_sha || '').slice(0, 12) }}…</code></td>
        </tr>
      </tbody>
    </table>
    <p v-else class="muted">该卷尚无正式页头。</p>
    <h3 class="muted">段文件</h3>
    <table v-if="segments.length">
      <thead><tr><th>段号</th><th>epoch</th><th>页数</th><th>字节</th><th>状态</th><th>路径标签</th></tr></thead>
      <tbody>
        <tr v-for="s in segments" :key="s.seg_no">
          <td>{{ s.seg_no }}</td><td>{{ s.epoch }}</td><td>{{ s.page_count }}</td>
          <td>{{ s.byte_size }}</td>
          <td :class="s.formal_status === 'formal' ? 'tag-ok' : 'tag-warn'">{{ s.formal_status }}</td>
          <td>{{ s.path_label }}</td>
        </tr>
      </tbody>
    </table>
    <p v-else class="muted">该卷尚无段文件，请先投喂字节。</p>
    <div v-if="consistency" class="theme-line-0" style="margin-top:12px">
      <strong :class="consistency.ok ? 'tag-ok' : 'tag-bad'">
        三面同源核验：{{ consistency.ok ? '通过' : '未通过' }}
      </strong>
      <div v-for="c in consistency.checks" :key="c.face" class="muted">
        <span :class="c.ok ? 'tag-ok' : 'tag-bad'">{{ c.ok ? '✓' : '✗' }}</span>
        {{ c.face }} · {{ c.detail }}
      </div>
    </div>
  </section>`
};
