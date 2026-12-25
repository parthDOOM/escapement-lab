/*
 * The pin registers against a model of docs/11-SEMANTICS.md 5, 6.3, 6.6, 8, 9 and 9.1 written from that text
 * alone: which copy of a pair's pins each context writes, who drives, what the pads show and when the copies
 * are said to differ. In every state, in step or not (formal/esc_under_env.v covers a pair that keeps step).
 *
 * One esc_pins, every input free but for what the core gives it (each proved in esc_core.v):
 *  - the configuration holds still during a run, and nothing acts on the pins outside one;
 *  - a DRIVE names only pins its context owns (H4), and the line unit only its owner's (L1);
 *  - the unit's owner is no understudy (its CONFIG faults, 9.1); lu_bank is its bank;
 *  - a context that stops or faults at an edge does not restart at it.
 */
`default_nettype none
module esc_pins_env (
    input wire        clk, rst_n, start, stop,
    input wire [3:0]  ctx_enable, ctx_bank,
    input wire [12:0] pin_owned,
    input wire [25:0] pin_owner,
    input wire [7:0]  pin_od,
    input wire [1:0]  ctx_under,
    input wire [7:0]  uio_in,
    input wire [4:0]  ib_in,
    input wire [12:0] pin_h,
    input wire [3:0]  c_drv, dead_k, rs_k,
    input wire [1:0]  sw_go,                // pair p swaps at this edge
    input wire [1:0]  u_waits,              // a restart of pair p's understudy is pending after this edge
    input wire [31:0] c_dmask, c_dval, c_doe,
    input wire        lu_owned,
    input wire [1:0]  lu_owner,
    input wire [7:0]  lu_claimed, lu_rel, lu_drv, lu_dval,
    input wire        lu_doe,
    input wire [1:0]  differ_clr
);
  // the run flag (9: a start wins over a stop)
  reg run;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) run <= 1'b0; else if (start) run <= 1'b1; else if (stop) run <= 1'b0;
  wire [1:0] und = ctx_under & {&ctx_enable[3:2], &ctx_enable[1:0]};
  wire [3:0] lu_sel = lu_owned ? 4'd1 << lu_owner : 4'd0;

  wire [7:0]  uio_out, uio_oe, lu_view, lu_view_h;
  wire [4:0]  ob_out;
  wire [12:0] psync, pin_val, pin_oe, o_s1, o_s3, o_kval, o_koe, o_uval, o_uoe;
  wire [31:0] vsync, owned_by;
  wire [51:0] pown, c_poe, c_pval;
  wire [1:0]  drv, differ;
  wire [3:0]  live;
  esc_pins dut (
      .clk(clk), .rst_n(rst_n), .start(start), .stop(stop), .run(run), .ctx_enable(ctx_enable),
      .ctx_bank(ctx_bank), .pin_owned(pin_owned), .pin_owner(pin_owner), .pin_od(pin_od), .und(und),
      .uio_in(uio_in), .ib_in(ib_in), .pin_h(pin_h), .uio_out(uio_out), .uio_oe(uio_oe), .ob_out(ob_out),
      .psync(psync), .vsync(vsync), .owned_by(owned_by), .pown(pown), .c_drv(c_drv), .c_dmask(c_dmask),
      .c_dval(c_dval), .c_doe(c_doe), .dead_k(dead_k), .rs_k(rs_k), .rs_both({rs_k[2], rs_k[0]} & u_waits), .sw_go(sw_go), .lu_owned(lu_owned),
      .lu_bank(ctx_bank[lu_owner]), .lu_sel(lu_sel), .lu_view(lu_view), .lu_view_h(lu_view_h),
      .lu_claimed(lu_claimed), .lu_rel(lu_rel), .lu_drv(lu_drv), .lu_dval(lu_dval), .lu_doe(lu_doe),
      .differ_clr(differ_clr), .drv(drv), .live(live), .differ(differ), .pin_val(pin_val), .pin_oe(pin_oe),
      .c_poe(c_poe), .o_s1(o_s1), .o_s3(o_s3), .o_kval(o_kval), .o_koe(o_koe), .o_uval(o_uval),
      .o_uoe(o_uoe), .c_pval(c_pval));

  // ---------------------------------------------------------------- the model
  // 5: phys(k, j) = j in bank A, 8 + j for j < 5 in bank B; so physical pin p is logical p, or p - 8
  function has(input bank, input [3:0] p);  has = bank ? (p >= 4'd8) : (p < 4'd8);  endfunction
  function bit_at(input bank, input [3:0] p, input [7:0] v);      // the bit of a logical vector for pin p
    bit_at = has(bank, p) & v[p[2:0]];
  endfunction
  reg  [12:0] val, oe, kval, koe, uval, uoe, s2, s3m, s1m;
  reg  [3:0]  lv;
  reg  [1:0]  dr, df;

  reg  [12:0] n_val, n_oe, n_kval, n_koe, n_uval, n_uoe;
  reg  [3:0]  n_lv;
  reg  [1:0]  n_dr, n_df;
  reg  [3:0]  own;                          // the contexts that own the pin (5, 9.1)
  reg         pv, po, qv, qo, un;           // the pin: as the lead or a lone context sets it, as u does
  integer     p, c;
  always @(*) begin
    n_lv = rs_k | (lv & ~dead_k);                                                     // 9.1 Driver
    for (c = 0; c < 2; c = c + 1) begin
      n_dr[c] = und[c] & (dr[c] ^ sw_go[c]);                                          // a swap,
      if (und[c] && !n_lv[2*c + n_dr[c]] && n_lv[2*c + !n_dr[c]]) n_dr[c] = ~n_dr[c]; // then the one that is live,
      if (rs_k[2*c] && u_waits[c]) n_dr[c] = 1'b0;                                    // or the lead of two that restart
    end
    n_df = df & ~(differ_clr & und);
    for (p = 0; p < 13; p = p + 1) begin
      un = pin_owned[p] & und[pin_owner[2*p + 1]];                                    // a pair's pin
      for (c = 0; c < 4; c = c + 1)
        own[c] = pin_owned[p] & ((pin_owner[2*p +: 2] == c[1:0]) | (un & pin_owner[2*p + 1] == c[1]));
      pv = un ? kval[p] : val[p];  po = un ? koe[p] : oe[p];
      qv = uval[p];                qo = uoe[p];
      // 6.3 the DRIVEs that retire, but on a pin the unit claims (6.6); 8, 9 the releases
      for (c = 0; c < 4; c = c + 1)
        if (c_drv[c] && bit_at(ctx_bank[c], p[3:0], c_dmask[8*c +: 8])
            && !(lu_owned && lu_owner == c[1:0] && bit_at(ctx_bank[c], p[3:0], lu_claimed))) begin
          if (c[0] && und[c[1]]) begin
            qv = bit_at(ctx_bank[c], p[3:0], c_dval[8*c +: 8]); qo = bit_at(ctx_bank[c], p[3:0], c_doe[8*c +: 8]);
          end else begin
            pv = bit_at(ctx_bank[c], p[3:0], c_dval[8*c +: 8]); po = bit_at(ctx_bank[c], p[3:0], c_doe[8*c +: 8]);
          end
        end
      for (c = 0; c < 4; c = c + 1)
        if (own[c] && (dead_k[c] || rs_k[c])) begin
          if (c[0] && und[c[1]]) qo = 1'b0; else po = 1'b0;
        end
      // 6.6 then the line unit
      if (bit_at(ctx_bank[lu_owner], p[3:0], lu_rel)) po = 1'b0;
      if (bit_at(ctx_bank[lu_owner], p[3:0], lu_drv)) begin
        pv = bit_at(ctx_bank[lu_owner], p[3:0], lu_dval); po = lu_doe;
      end
      // 9.1 a pair's pin: driver k shows its copy of cycle t, driver u the one it has after E_t
      if (un) begin
        n_kval[p] = pv; n_koe[p] = po; n_uval[p] = qv; n_uoe[p] = qo;
        n_val[p] = n_dr[pin_owner[2*p + 1]] ? qv : kval[p];
        n_oe[p]  = n_dr[pin_owner[2*p + 1]] ? qo : koe[p];
        if (&n_lv[2*pin_owner[2*p + 1] +: 2] && ((koe[p] != qo) || (koe[p] && qo && kval[p] != qv)))
          n_df[pin_owner[2*p + 1]] = 1'b1;                                            // 9.1 Difference flag
      end else begin
        n_kval[p] = 1'b0; n_koe[p] = 1'b0; n_uval[p] = 1'b0; n_uoe[p] = 1'b0; n_val[p] = pv; n_oe[p] = po;
      end
    end
  end
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      {val, oe, kval, koe, uval, uoe, s1m, s2, s3m} <= 0; lv <= 4'd0; dr <= 2'd0; df <= 2'd0;
    end else begin
      s1m <= {ib_in, uio_in}; s2 <= s1m; s3m <= s2;
      if (start) begin {val, oe, kval, koe, uval, uoe} <= 0; lv <= ctx_enable; dr <= 2'd0; df <= 2'd0; end
      else if (stop) begin oe <= 13'd0; koe <= 13'd0; uoe <= 13'd0; end               // 9 Stop
      else if (run) begin
        {val, oe, kval, koe, uval, uoe} <= {n_val, n_oe, n_kval, n_koe, n_uval, n_uoe};
        lv <= n_lv; dr <= n_dr; df <= n_df;
      end else df <= df & ~(differ_clr & und);
    end

  // ---------------------------------------------------------------- what the core gives the pins
  reg f_past = 1'b0;
  always @(posedge clk) f_past <= 1'b1;
  always @(*) if (!f_past) assume (!rst_n);
  always @(posedge clk) if (f_past && run)
    assume ($stable({ctx_enable, ctx_bank, pin_owned, pin_owner, pin_od, ctx_under}));
  integer a;
  always @(*) begin
    if (!run || start || stop) assume ({dead_k, rs_k, lu_rel, lu_drv} == 24'd0);
    if (!run) assume (c_drv == 4'd0);
    assume ((dead_k & rs_k) == 4'd0);
    for (a = 0; a < 4; a = a + 1) if (c_drv[a]) assume ((c_dmask[8*a +: 8] & ~owned_by[8*a +: 8]) == 8'd0);
    assume (((lu_claimed | lu_rel | lu_drv) & ~(lu_owned ? owned_by[8*lu_owner +: 8] : 8'd0)) == 8'd0);
    if (lu_owned) assume (!(lu_owner[0] && und[lu_owner[1]]));
  end

  // ---------------------------------------------------------------- the claim
  integer q, r;
  always @(*) if (rst_n) begin
    PN1: assert (pin_val == val && pin_oe == oe);                                     // the pin registers
    if (run) PN2: assert ({o_kval, o_koe, o_uval, o_uoe} == {kval, koe, uval, uoe});
    if (run && und[0]) PN3a: assert (live[1:0] == lv[1:0] && differ[0] == df[0]);
    if (run && und[1]) PN3b: assert (live[3:2] == lv[3:2] && differ[1] == df[1]);
    if (run) PN4: assert (drv == dr);
    // 5 Outputs: open drain never drives high, a released bank B output is high
    PN5: assert (uio_out == (val[7:0] & ~pin_od) && uio_oe == (oe[7:0] & (~pin_od | ~val[7:0]))
                 && ob_out == (val[12:8] | ~oe[12:8]));
    // 5 Inputs; 9.1 "One tick behind": an understudy sees psync of the cycle before
    PN6: assert (o_s1 == s1m && psync == s2);
  end
  generate
    genvar gc, gj;
    for (gc = 0; gc < 4; gc = gc + 1) begin : g_v
      wire [12:0] src = (gc[0] && und[gc/2]) ? s3m : s2;
      wire [7:0]  exp = ctx_bank[gc] ? {3'd0, src[12:8]} : src[7:0];
      always @(*) if (rst_n && run) assert (vsync[8*gc +: 8] == exp);                 // PN7
      for (gj = 0; gj < 8; gj = gj + 1) begin : g_o                                   // PN8: who owns what
        wire [3:0] ph = ctx_bank[gc] ? 4'd8 + gj : gj;
        wire       ex = ctx_bank[gc] ? (gj < 5) : 1'b1;
        always @(*) if (rst_n)
          assert (owned_by[8*gc + gj] == (ex && pin_owned[ph] && (pin_owner[2*ph +: 2] == gc
                                          || (und[gc/2] && pin_owner[2*ph + 1] == gc/2))));
      end
    end
  endgenerate
  always @(*) if (rst_n && run) begin
    cover (drv[0] && pin_oe != 13'd0);                    // an understudy drives a pin
    cover (differ[1] && drv[1]);
    cover (und == 2'd0 && lu_drv != 8'd0 && pin_oe != 13'd0);
  end
endmodule
`default_nettype wire
