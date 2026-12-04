/* ViewDrum · 转鼓页（tannbark-03 主闸）
 * 主链路：转鼓超载报警未清除禁合闸运转。
 * 灯色（lamp）与可否合闸（can_close）一律绑定服务端权威投影，
 * 前端不自行把未清报警刷成可合闸假绿；后端同事务闸为最终边界。
 */
const ViewDrum = {
  props: { canWrite: Boolean },
  emits: ["msg", "goto"],
  data() {
    return {
      drums: [],
      selectedId: null,
      drum: null,
      busyClear: false,
      busyClose: false,
      actionErr: "",
      closeChannel: "转鼓页",
      clearForm: { alarm_code: "", verify_code: "", note: "" },
    };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        const r = await BarkApi.drums();
        this.drums = r.items || [];
        if (this.selectedId === null) {
          const accident =
            this.drums.find((d) => d.drum_code === "ZG-BING-03") ||
            this.drums.find((d) => d.alarm_active) ||
            this.drums[0];
          if (accident) this.selectedId = accident.id;
        }
        await this.loadDetail();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async loadDetail() {
      if (!this.selectedId) return;
      try {
        const r = await BarkApi.drumDetail(this.selectedId);
        this.drum = r.item;
        const active = (this.drum.alarms || []).find((a) => a.state === "未清除");
        this.clearForm.alarm_code = active
          ? active.alarm_code
          : this.drum.overload_lamp
            ? this.drum.overload_lamp.alarm_code
            : "";
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    selectDrum(id) {
      this.selectedId = id;
      this.actionErr = "";
      this.loadDetail();
    },
    async doClear() {
      if (!this.clearForm.verify_code.trim()) {
        this.$emit("msg", "请填写超载清除核验单号");
        return;
      }
      this.busyClear = true;
      this.actionErr = "";
      try {
        await BarkApi.drumClearAlarm(this.selectedId, { ...this.clearForm });
        this.$emit("msg", "超载清除核验已落库，超载灯由红转绿");
        this.clearForm.verify_code = "";
        this.clearForm.note = "";
        await this.reload();
      } catch (e) {
        this.actionErr = e.message;
        this.$emit("msg", e.message);
      } finally {
        this.busyClear = false;
      }
    },
    async doClose() {
      this.busyClose = true;
      this.actionErr = "";
      try {
        const r = await BarkApi.drumClose(this.selectedId, { channel: this.closeChannel });
        const code = r.stamp && r.stamp.stamp_code;
        this.$emit("msg", `正式合闸戳已与清除核验同事务落库：${code}`);
        await this.reload();
      } catch (e) {
        this.actionErr = e.message;
        this.$emit("msg", e.message);
        await this.loadDetail();
      } finally {
        this.busyClose = false;
      }
    },
    gotoInterlock() {
      this.$emit('goto', 'interlock');
    },
  },
  template: `
  <div>
    <div class="panel f03-banner">
      <h3>鞣制大厅 · 转鼓超载联锁（编号 tannbark-03）</h3>
      <p class="chain-line">主链路：转鼓超载报警未清除禁合闸运转</p>
      <p class="f03-fingerprint">事故指纹（现场）：丙班超载报警未清却合闸运转转鼓　｜　夹具（复现）：超载未清却合闸运转</p>
      <p class="f03-path">落库口径（取舍段写死）：择甲路径——超载清除核验与正式合闸写入同事务落库，失败则正式合闸栏零新增；不启用乙路径影子合闸匣。争用锁名：超载合闸锁。</p>
      <button class="btn btn-ghost" @click="gotoInterlock">页序下一步：核联锁页（只读监核）→</button>
    </div>

    <div class="panel">
      <h3>转鼓台账 · 超载灯与合闸戳分栏</h3>
      <table class="data">
        <thead>
          <tr>
            <th>转鼓编号</th><th>班次</th><th>负荷</th>
            <th>超载灯（报警栏）</th><th>合闸戳（正式栏）</th>
            <th>开关/运转</th><th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="d in drums" :key="d.id" :class="{ 'row-selected': d.id === selectedId }">
            <td>{{ d.drum_code }}<br /><small class="muted">{{ d.name }}</small></td>
            <td>{{ d.shift }}</td>
            <td>{{ d.current_load_kg }}kg<br />
              <small :class="d.load_pct > 100 ? 'text-danger' : 'text-ok'">{{ d.load_pct }}%</small>
            </td>
            <td>
              <span class="lamp" :class="d.lamp === 'red' ? 'lamp-red' : 'lamp-green'"></span>
              <span :class="d.lamp === 'red' ? 'text-danger' : 'text-ok'">{{ d.lamp_text }}</span>
            </td>
            <td>
              <span v-if="d.latest_stamp_code" class="tag ok mono">{{ d.latest_stamp_code }}</span>
              <span v-else class="tag">无正式戳</span>
            </td>
            <td>{{ d.switch_state }} / {{ d.run_state }}</td>
            <td><button class="btn" @click="selectDrum(d.id)">核该机</button></td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="panel" v-if="drum">
      <h3>转鼓 {{ drum.drum_code }} · 主闸状态（服务端权威投影）</h3>
      <div class="lamp-banner" :class="drum.lamp === 'red' ? 'red' : 'green'">
        <span class="lamp lamp-lg" :class="drum.lamp === 'red' ? 'lamp-red' : 'lamp-green'"></span>
        <div class="lamp-banner-text">
          <div class="chain-line">{{ drum.lamp_text }}</div>
          <div class="f03-fingerprint mono">lamp={{ drum.lamp }} ｜ alarm_active={{ drum.alarm_active }} ｜ can_close={{ drum.can_close }}</div>
        </div>
        <div class="gate-label" :class="drum.can_close ? 'text-ok' : 'text-danger'">
          {{ drum.can_close ? '可合闸' : '禁合闸' }}
        </div>
      </div>

      <div class="split-cols">
        <div class="sub-panel">
          <h4>超载灯栏（drum_overload_alarms）</h4>
          <table class="data" v-if="drum.overload_lamp">
            <thead><tr><th>报警单号</th><th>负荷率</th><th>状态</th><th>清除核验</th></tr></thead>
            <tbody>
              <tr>
                <td class="mono">{{ drum.overload_lamp.alarm_code }}</td>
                <td :class="drum.overload_lamp.load_pct > 100 ? 'text-danger' : ''">{{ drum.overload_lamp.load_pct }}%</td>
                <td><span class="tag" :class="drum.overload_lamp.state === '未清除' ? 'bad' : 'ok'">{{ drum.overload_lamp.state }}</span></td>
                <td>{{ drum.overload_lamp.verify_code || '—' }}</td>
              </tr>
            </tbody>
          </table>
          <p class="hint-line" v-else>当前无未清除超载报警（红灯已灭或从未报警）。</p>
        </div>
        <div class="sub-panel">
          <h4>合闸戳栏（drum_close_stamps 正式栏）</h4>
          <p class="hint-line" v-if="!drum.stamps.length">正式合闸栏零行——报警未清时任何合闸尝试都不会在此新增。</p>
          <table class="data" v-else>
            <thead><tr><th>合闸戳号</th><th>边界</th><th>操作人</th><th>来源</th><th>时间</th></tr></thead>
            <tbody>
              <tr v-for="s in drum.stamps" :key="s.id">
                <td class="mono">{{ s.stamp_code }}</td>
                <td>{{ s.boundary }}</td>
                <td>{{ s.operator }}</td>
                <td>{{ s.channel }}</td>
                <td class="mono">{{ s.committed_at }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="panel" v-if="canWrite && drum">
      <h3>超载清除核验（红灯灭的唯一合法入口）</h3>
      <div class="row">
        <label>报警单号
          <select v-model="clearForm.alarm_code">
            <option value="">选择报警</option>
            <option v-for="a in drum.alarms" :key="a.id" :value="a.alarm_code">
              {{ a.alarm_code }} · {{ a.state }} · {{ a.load_pct }}%
            </option>
          </select>
        </label>
        <label>清除核验单号<input v-model="clearForm.verify_code" placeholder="如 CLR-F03-BING-03-01" /></label>
        <label>核验备注<input v-model="clearForm.note" placeholder="减载/双人核验等" /></label>
        <button class="btn" :disabled="busyClear || !clearForm.alarm_code" @click="doClear">提交清除核验</button>
      </div>
      <p class="hint-line">核验落库后超载灯转绿；正式合闸时联锁服务在同一事务内再复读报警状态，页面状态仅作展示。</p>
    </div>

    <div class="panel" v-if="canWrite && drum">
      <h3>正式合闸运转（甲路径：核验与写入同事务）</h3>
      <div class="row">
        <label>来源栏
          <select v-model="closeChannel">
            <option value="转鼓页">转鼓页</option>
            <option value="联锁页">联锁页留痕（不代合）</option>
          </select>
        </label>
        <button class="btn btn-danger"
          :disabled="busyClose || !drum.can_close || drum.switch_state === '合闸'"
          @click="doClose">
          {{ busyClose ? '合闸中…' : '正式合闸并运转' }}
        </button>
        <span class="gate-state" :class="drum.can_close ? 'text-ok' : 'text-danger'">
          {{ drum.can_close ? '可合闸' : '禁合闸' }}
        </span>
      </div>
      <p class="hint-line" v-if="!drum.can_close">
        主链路：转鼓超载报警未清除禁合闸运转——按钮已按服务端 can_close 禁用；
        即使绕过页面直发请求，后端同事务策略闸仍会拒绝，正式合闸栏零新增。
      </p>
      <p class="msg" v-if="actionErr">{{ actionErr }}</p>
    </div>
    <div class="panel" v-else-if="!canWrite">
      <h3>正式合闸</h3>
      <p class="hint-line">只读账号无写权限；超载清除核验与正式合闸由工段长账号 tanner 执行。</p>
    </div>
  </div>
  `,
};
