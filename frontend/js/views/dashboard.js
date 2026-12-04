const ViewDashboard = {
  emits: ["msg"],
  data() {
    return { stats: {}, meta: null };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        const [d, m] = await Promise.all([BarkApi.dashboard(), BarkApi.meta()]);
        this.stats = d.data || {};
        this.meta = m;
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="flow-chain">
      <span>生皮入池</span><span class="sep">→</span>
      <span>浸酸测值</span><span class="sep">→</span>
      <span>鞣液封存</span><span class="sep">→</span>
      <span>鞣制结批</span><span class="sep">→</span>
      <span>厚度检选</span><span class="sep">→</span>
      <span>成革库位</span><span class="sep">→</span>
      <span>裁样发运</span>
    </div>
    <div class="panel f03-banner">
      <h3>转鼓超载联锁 · tannbark-03</h3>
      <p class="chain-line">主链路：转鼓超载报警未清除禁合闸运转</p>
      <p class="f03-path">本页仅作总览计数，处置与核读请按页序先开「转鼓超载联锁」页、再核「合闸联锁」页；夜班核验不得用总览步进代替通读。</p>
      <div class="stat-grid">
        <div class="stat-card">
          <div class="num" :class="stats.drum_overload_active ? 'text-danger' : 'text-ok'">{{ stats.drum_overload_active || 0 }}</div>
          <div class="lbl">未清超载报警</div>
        </div>
        <div class="stat-card"><div class="num">{{ stats.drum_close_stamps || 0 }}</div><div class="lbl">正式合闸戳</div></div>
        <div class="stat-card"><div class="num">{{ stats.drum_units || 0 }}</div><div class="lbl">转鼓台账</div></div>
      </div>
    </div>
    <div class="panel">
      <h3>台账概览</h3>
      <div class="stat-grid">
        <div class="stat-card"><div class="num">{{ stats.hide_lots || 0 }}</div><div class="lbl">生皮批次</div></div>
        <div class="stat-card"><div class="num">{{ stats.pools || 0 }}</div><div class="lbl">入池单</div></div>
        <div class="stat-card"><div class="num">{{ stats.sealed_recipes || 0 }}</div><div class="lbl">已封存配方</div></div>
        <div class="stat-card"><div class="num">{{ stats.formal_batches || 0 }}</div><div class="lbl">正式结批</div></div>
        <div class="stat-card"><div class="num">{{ stats.passed_gauge || 0 }}</div><div class="lbl">合格检厚</div></div>
        <div class="stat-card"><div class="num">{{ stats.cut_orders || 0 }}</div><div class="lbl">发运单</div></div>
      </div>
      <button class="btn" style="margin-top:12px" @click="reload">刷新</button>
    </div>
    <div class="panel" v-if="meta">
      <h3>系统元信息</h3>
      <p style="font-size:0.88rem;line-height:1.7;color:#e8dcc8">
        {{ meta.name }} · {{ meta.domain }} / {{ meta.subdomain }}<br/>
        端口 {{ meta.port }} · 不变量：{{ (meta.invariants||[]).join('；') }}
      </p>
    </div>
  </div>
  `,
};