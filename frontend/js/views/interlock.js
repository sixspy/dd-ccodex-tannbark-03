/* ViewInterlock · 合闸联锁页（tannbark-03）
 * 定位：只读监核与留痕复核。灯灭前禁借联锁页代合——
 * 本页不提供任何合闸写入动作，处置一律跳转转鼓页主闸执行。
 * 联改落点复核：锁争用服务（超载合闸锁）与正式合闸栏台账在此同屏核读。
 */
const ViewInterlock = {
  props: { canWrite: Boolean },
  emits: ["msg", "goto"],
  data() {
    return { drums: [], locks: [], stamps: [] };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        const [d, l, s] = await Promise.all([
          BarkApi.drums(),
          BarkApi.locks(),
          BarkApi.drumStamps(),
        ]);
        this.drums = d.items || [];
        this.locks = (l.items || []).filter((x) => x.kind === "超载合闸锁");
        this.stamps = s.items || [];
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    drumCode(id) {
      const d = this.drums.find((x) => x.id === id);
      return d ? d.drum_code : "#" + id;
    },
    gotoDrum() {
      this.$emit('goto', 'drum');
    },
  },
  template: `
  <div>
    <div class="panel f03-banner">
      <h3>合闸联锁监核（tannbark-03 · 第二页核读）</h3>
      <p class="chain-line">主链路：转鼓超载报警未清除禁合闸运转</p>
      <p class="f03-path">
        落库口径：甲路径——超载清除核验与正式合闸写入同事务，失败则正式栏零新增；
        争用段另起，锁名「超载合闸锁」，UNIQUE(kind, ref_id) 加逐次唯一 holder，
        并发双请求只允许一成一拒。本页只读，不代合。
      </p>
      <button class="btn" @click="gotoDrum">回转鼓页主闸处置 →</button>
      <button class="btn btn-ghost" style="margin-left:8px" @click="reload">刷新监核</button>
    </div>

    <div class="panel">
      <h3>转鼓联锁总览 · 超载灯与合闸戳分栏</h3>
      <table class="data">
        <thead>
          <tr><th>转鼓</th><th>班次</th><th>超载灯</th><th>合闸戳</th><th>服务端判定</th><th>处置</th></tr>
        </thead>
        <tbody>
          <tr v-for="d in drums" :key="d.id">
            <td>{{ d.drum_code }}<br /><small class="muted">{{ d.name }}</small></td>
            <td>{{ d.shift }}</td>
            <td>
              <span class="lamp" :class="d.lamp === 'red' ? 'lamp-red' : 'lamp-green'"></span>
              <span :class="d.lamp === 'red' ? 'text-danger' : 'text-ok'">{{ d.lamp_text }}</span>
            </td>
            <td>
              <span v-if="d.latest_stamp_code" class="tag ok mono">{{ d.latest_stamp_code }}</span>
              <span v-else class="tag">无正式戳</span>
            </td>
            <td>
              <span :class="d.can_close ? 'text-ok' : 'text-danger'">
                {{ d.can_close ? '可合闸' : '禁合闸' }}
              </span>
              <small class="muted">（{{ d.switch_state }}/{{ d.run_state }}）</small>
            </td>
            <td><button class="btn" @click="gotoDrum">去转鼓页</button></td>
          </tr>
        </tbody>
      </table>
      <p class="hint-line">灯灭（红灯转绿）前，禁止以本联锁页或任何来源栏代合；来源栏仅作留痕。</p>
    </div>

    <div class="split-cols">
      <div class="panel">
        <h3>锁争用服务 · 超载合闸锁当前持有</h3>
        <table class="data" v-if="locks.length">
          <thead><tr><th>锁名</th><th>转鼓id</th><th>holder令牌</th><th>取得时间</th></tr></thead>
          <tbody>
            <tr v-for="lk in locks" :key="lk.id">
              <td>{{ lk.kind }}</td>
              <td>{{ lk.ref_id }}</td>
              <td class="mono">{{ lk.holder }}</td>
              <td class="mono">{{ lk.acquired_at }}</td>
            </tr>
          </tbody>
        </table>
        <p class="hint-line" v-else>当前无持锁行：合闸临界区已结束并释放；并发双成时败者会在此前被 UNIQUE 锁拦截。</p>
      </div>

      <div class="panel">
        <h3>正式合闸栏台账（全量留痕）</h3>
        <table class="data" v-if="stamps.length">
          <thead><tr><th>合闸戳号</th><th>转鼓</th><th>边界</th><th>操作人</th><th>来源</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="s in stamps" :key="s.id">
              <td class="mono">{{ s.stamp_code }}</td>
              <td>{{ drumCode(s.drum_id) }}</td>
              <td>{{ s.boundary }}</td>
              <td>{{ s.operator }}</td>
              <td>{{ s.channel }}</td>
              <td class="mono">{{ s.committed_at }}</td>
            </tr>
          </tbody>
        </table>
        <p class="hint-line" v-else>正式合闸栏暂无行：事故机位报警未清，任何合闸均被同事务闸拒绝、零新增。</p>
      </div>
    </div>
  </div>
  `,
};
