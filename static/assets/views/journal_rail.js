window.WalsegJournalRail = {
  name: "WalsegJournalRail",
  props: { entries: Array },
  methods: {
    actionClass(action) {
      if (action === "head_formal") return "tag-ok";
      if (action === "head_replay") return "tag-warn";
      return "muted";
    },
  },
  template: `
  <section class="panel">
    <h2>回放日志册</h2>
    <p class="muted">检查点、投喂、页头裁定与段切换动作按 LSN 序落账。</p>
    <table v-if="entries.length">
      <thead><tr><th>时间</th><th>卷</th><th>段</th><th>LSN</th><th>动作</th><th>摘要</th></tr></thead>
      <tbody>
        <tr v-for="e in entries" :key="e.id">
          <td>{{ e.created_at }}</td><td>{{ e.volume_id }}</td><td>{{ e.seg_no }}</td>
          <td>{{ e.lsn }}</td>
          <td :class="actionClass(e.action)">{{ e.action }}</td>
          <td>{{ e.detail }}</td>
        </tr>
      </tbody>
    </table>
    <p v-else class="muted">暂无日志。</p>
    <p class="muted">seed_segment 行来自 fixtures 冷启动；ingest 行摘要含 good/total 与 conflict 数。</p>
    <p class="muted">head_formal 表示该 LSN 先到先占落正式台账；被拒的冲突头不写 journal 正式行，只留隔离廊。</p>
  </section>`
};
