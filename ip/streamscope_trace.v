// One clock domain. DEMO=0 listens only. DEMO=1 uses an internal test stream.
module streamscope_trace #(parameter integer DEMO=0) (
    (* X_INTERFACE_INFO="xilinx.com:signal:clock:1.0 clk CLK",
       X_INTERFACE_PARAMETER="ASSOCIATED_BUSIF S_AXI, ASSOCIATED_RESET reset_n" *)
    input wire clk,
    (* X_INTERFACE_INFO="xilinx.com:signal:reset:1.0 reset_n RST",
       X_INTERFACE_PARAMETER="POLARITY ACTIVE_LOW" *)
    input wire reset_n,
    input wire probe_valid, probe_ready, probe_last,
    input wire [3:0] probe_keep,
    input wire [31:0] probe_data,
    input wire [11:0] s_axi_awaddr, s_axi_araddr,
    input wire [2:0] s_axi_awprot, s_axi_arprot,
    input wire s_axi_awvalid, s_axi_wvalid, s_axi_arvalid, s_axi_rready, s_axi_bready,
    input wire [31:0] s_axi_wdata,
    input wire [3:0] s_axi_wstrb,
    output wire s_axi_awready, s_axi_wready, s_axi_arready,
    output wire s_axi_bvalid, s_axi_rvalid,
    output wire [1:0] s_axi_bresp, s_axi_rresp,
    output wire [31:0] s_axi_rdata,
    output wire frozen
);
    trace_axil #(.DEMO(DEMO)) core(
        .clk(clk),
        .reset_n(reset_n),
        .probe_valid(probe_valid),
        .probe_ready(probe_ready),
        .probe_last(probe_last),
        .probe_keep(probe_keep),
        .probe_data(probe_data),
        .s_axi_awaddr(s_axi_awaddr),
        .s_axi_araddr(s_axi_araddr),
        .s_axi_awprot(s_axi_awprot),
        .s_axi_arprot(s_axi_arprot),
        .s_axi_awvalid(s_axi_awvalid),
        .s_axi_wvalid(s_axi_wvalid),
        .s_axi_arvalid(s_axi_arvalid),
        .s_axi_rready(s_axi_rready),
        .s_axi_bready(s_axi_bready),
        .s_axi_wdata(s_axi_wdata),
        .s_axi_wstrb(s_axi_wstrb),
        .s_axi_awready(s_axi_awready),
        .s_axi_wready(s_axi_wready),
        .s_axi_arready(s_axi_arready),
        .s_axi_bvalid(s_axi_bvalid),
        .s_axi_rvalid(s_axi_rvalid),
        .s_axi_bresp(s_axi_bresp),
        .s_axi_rresp(s_axi_rresp),
        .s_axi_rdata(s_axi_rdata),
        .frozen(frozen)
    );
endmodule
