// One clock domain. DEMO=0 listens only. DEMO=1 uses an internal test stream.
module trace_axil #(parameter integer DEMO=0) (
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
    output logic s_axi_bvalid, s_axi_rvalid,
    output logic [1:0] s_axi_bresp, s_axi_rresp,
    output logic [31:0] s_axi_rdata,
    output wire frozen
);
    logic have_a,have_w,reading,control_addr;
    logic [3:0] command;
    logic [11:0] addr;
    wire execute=have_a && have_w;
    wire arm=execute && control_addr && command[0];
    wire manual=execute && control_addr && command[1];
    assign s_axi_awready=reset_n && !have_a && !s_axi_bvalid;
    assign s_axi_wready=reset_n && !have_w && !s_axi_bvalid;
    assign s_axi_arready=reset_n && !reading && !s_axi_rvalid;
    always @(posedge clk) begin
        if (!reset_n) begin
            have_a<=0; have_w<=0; s_axi_bvalid<=0;
            control_addr<=0; command<=0; s_axi_bresp<=0;
        end else begin
            if (s_axi_awvalid && s_axi_awready) begin
                control_addr<=s_axi_awaddr==0;
                have_a<=1;
            end
            if (s_axi_wvalid && s_axi_wready) begin
                command<=s_axi_wstrb[0] ? s_axi_wdata[3:0] : 0;
                have_w<=1;
            end
            if (s_axi_bready) s_axi_bvalid<=0;
            if (execute) begin
                have_a<=0; have_w<=0;
                s_axi_bvalid<=1;
                s_axi_bresp<=control_addr ? 0 : 2;
            end
        end
    end
    wire tvalid,tready,tlast;
    wire [31:0] tdata,event_cycle;
    wire [3:0] tkeep;
    wire [2:0] cause;
    wire [8:0] count;
    wire [38:0] result;
    generate if (DEMO!=0) begin : internal_stream
        stream_traffic src(.start(arm),.mode(command[3:2]),.*);
    end else begin : external_stream
        assign {tvalid,tready,tlast,tkeep,tdata}=
               {probe_valid,probe_ready,probe_last,probe_keep,probe_data};
    end endgenerate
    axis_trace capture(.index_in(s_axi_araddr[10:3]),.*);
    logic readable;
    always @(posedge clk) begin
        if (!reset_n) begin
            reading<=0; s_axi_rvalid<=0; s_axi_rdata<=0;
            s_axi_rresp<=0; addr<=0; readable<=0;
        end else begin
            if (s_axi_rready) s_axi_rvalid<=0;
            if (s_axi_arvalid && s_axi_arready) begin
                addr<=s_axi_araddr;
                reading<=1;
                readable<=frozen && !arm && {1'b0,s_axi_araddr[10:3]}<count;
            end
            if (reading) begin
                reading<=0; s_axi_rvalid<=1;
                s_axi_rresp<=0; s_axi_rdata<=0;
                case (addr)
                    12'h000: s_axi_rdata<=32'h53535431;
                    12'h004: s_axi_rdata<={15'b0,count,3'b0,DEMO!=0,cause,frozen};
                    12'h008: s_axi_rdata<=event_cycle;
                    12'h00c: s_axi_rdata<=32;
                    default: if (addr[11] && addr[1:0]==0 && readable)
                        s_axi_rdata<=addr[2] ? {25'b0,result[38:32]} : result[31:0];
                    else s_axi_rresp<=2;
                endcase
            end
        end
    end
endmodule
