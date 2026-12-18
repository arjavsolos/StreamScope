// Single clock, 32-bit AXI4-Lite slave. Address is a local byte offset.
// One outstanding read and one outstanding write. No combinational I/O paths.
module axis_monitor_axil #(parameter integer BYTES=4) (
    input wire clk, reset_n, tvalid, tready, tlast,
    input wire [8*BYTES-1:0] tdata,
    input wire [BYTES-1:0] tkeep,
    input wire [7:0] awaddr, araddr,
    input wire awvalid, wvalid, arvalid, bready, rready,
    input wire [31:0] wdata,
    input wire [3:0] wstrb,
    output wire awready, wready, arready,
    output logic bvalid, rvalid,
    output logic [1:0] bresp, rresp,
    output logic [31:0] rdata,
    output wire fault_irq
);
    logic have_addr, have_data;
    logic [7:0] addr;
    logic [15:0] payload, stall_limit, consecutive;
    logic [1:0] lanes;
    wire [1:0] command=lanes[0] ? payload[1:0] : 2'b0;
    logic timed_out, saved_timeout;
    logic [15:0] packet_length, packet_index;
    logic [1:0] frame_error, saved_frame_error;
    logic overdue;
    logic [31:0] snapshot [0:7];
    logic captured;
    wire [31:0] live [0:7];
    wire [2:0] fault;
    wire clipped;
    // Level interrupt from sticky live state, independent of snapshots.
    assign fault_irq = |fault || timed_out || (|frame_error);
    assign live[0]={28'b0,clipped,fault};
    wire execute=have_addr && have_data;
    wire control=execute && addr==0;
    wire clear=control && command[1];

    wire set_limit=execute && addr==8'h2c;
    // Count consecutive blocked samples, never idle or accepted samples.
    always @(posedge clk) begin
        if (!reset_n) begin
            stall_limit<=0; consecutive<=0; timed_out<=0; saved_timeout<=0;
        end else begin
            if (control && command[0]) saved_timeout<=timed_out;
            if (set_limit && lanes[0]) stall_limit[7:0]<=payload[7:0];
            if (set_limit && lanes[1]) stall_limit[15:8]<=payload[15:8];
            if (clear || (set_limit && |lanes)) begin
                consecutive<=0;
                if (clear) timed_out<=0;
            end else if (!tvalid || tready) consecutive<=0;
            else if (stall_limit!=0 && !timed_out) begin
                consecutive<=consecutive+1'b1;
                if (consecutive==stall_limit-1'b1) timed_out<=1;
            end
        end
    end

    wire set_length=execute && addr==8'h30;
    wire accepted=tvalid && tready;
    wire expected_end=(packet_index==packet_length-1'b1);
    // Check a fixed packet size. After an overdue LAST wait for a real boundary.
    always @(posedge clk) begin
        if (!reset_n) begin
            packet_length<=0; packet_index<=0; overdue<=0;
            frame_error<=0; saved_frame_error<=0;
        end else begin
            if (control && command[0]) saved_frame_error<=frame_error;
            if (set_length && lanes[0]) packet_length[7:0]<=payload[7:0];
            if (set_length && lanes[1]) packet_length[15:8]<=payload[15:8];
            if (clear || (set_length && |lanes)) begin
                packet_index<=0; overdue<=0;
                if (clear) frame_error<=0;
            end else if (accepted && packet_length!=0) begin
                if (!overdue && frame_error==0 && tlast!=expected_end)
                    frame_error<=tlast ? 2'b01 : 2'b10;
                if (tlast) begin
                    packet_index<=0; overdue<=0;
                end else if (expected_end) overdue<=1;
                else packet_index<=packet_index+1'b1;
            end
        end
    end

    axis_monitor #(.BYTES(BYTES)) tap (
        .clk(clk),.reset_n(reset_n),.clear(clear),
        .tvalid(tvalid),.tready(tready),.tlast(tlast),.tkeep(tkeep),.tdata(tdata),
        .cycles(live[1]),.bytes_seen(live[2]),.packets(live[3]),
        .stalls(live[4]),.longest_stall(live[5]),.first_fault(fault),
        .first_fault_cycle(live[6]),.beats(live[7]),.saturated(clipped)
    );
    assign awready=!have_addr && !bvalid;
    assign wready=!have_data && !bvalid;
    assign arready=!rvalid;
    integer i;
    always @(posedge clk) begin
        if (!reset_n) begin
            have_addr<=0; have_data<=0; addr<=0; payload<=0; lanes<=0;
            bvalid<=0; bresp<=0; rvalid<=0; rresp<=0; rdata<=0;
            captured<=0;
            for(i=0;i<8;i=i+1) snapshot[i]<=0;
        end else begin
            if (awvalid && awready) begin
                addr<=awaddr;
                have_addr<=1;
            end
            if (wvalid && wready) begin
                payload<=wdata[15:0]; lanes<=wstrb[1:0];
                have_data<=1;
            end
            if (bready) bvalid<=0;
            if (execute) begin
                have_addr<=0; have_data<=0;
                bvalid<=1;
                bresp<=(control || set_limit || set_length) ? 2'b00 : 2'b10;
                // Capture before clear so software can close a measurement window.
                if (control && command[0]) begin
                    captured<=1;
                    for(i=0;i<8;i=i+1) snapshot[i]<=live[i];
                end
            end
            if (rready) rvalid<=0;
            if (arvalid && arready) begin
                rvalid<=1; rresp<=0;
                case(araddr)
                    8'h00: rdata<=0;
                    8'h04: rdata<={24'b0,saved_frame_error,saved_timeout,captured,snapshot[0][3:0]};
                    8'h08: rdata<=snapshot[1];
                    8'h0c: rdata<=snapshot[2];
                    8'h10: rdata<=snapshot[3];
                    8'h14: rdata<=snapshot[4];
                    8'h18: rdata<=snapshot[5];
                    8'h1c: rdata<={29'b0,snapshot[0][2:0]};
                    8'h20: rdata<=snapshot[6];
                    8'h24: rdata<=snapshot[7];
                    8'h28: rdata<=32'h0000_0203;
                    8'h30: rdata<={16'b0,packet_length};
                    8'h2c: rdata<={16'b0,stall_limit};
                    default: begin rdata<=0; rresp<=2'b10; end
                endcase
            end
        end
    end
endmodule
