// Compare ordered, equal-width beats on either side of a transparent pipeline.
// Both taps share one clock. No traffic is driven. Re-arm only after draining.
module axis_pair #(
    parameter integer BYTES=4,
    parameter integer DEPTH=16,
    localparam integer COUNT=$clog2(DEPTH+1),
    localparam integer PTR=DEPTH>1 ? $clog2(DEPTH) : 1,
    localparam integer WORD=9*BYTES+1
)(
    input wire clk, reset_n, clear,
    input wire in_valid, in_ready, in_last, out_valid, out_ready, out_last,
    input wire [BYTES*8-1:0] in_data, out_data,
    input wire [BYTES-1:0] in_keep, out_keep,
    output logic [COUNT-1:0] pending,
    output logic [3:0] error,
    output logic [31:0] matched
);
    logic [WORD-1:0] fifo [0:DEPTH-1];
    logic [PTR-1:0] rd, wr;
    wire push=in_valid && in_ready;
    wire pop=out_valid && out_ready;
    wire empty=pending==0;
    wire bypass=empty && push && pop;
    wire [WORD-1:0] incoming={in_last,in_keep,in_data};
    wire expected_last;
    wire [BYTES-1:0] expected_keep;
    wire [8*BYTES-1:0] expected_data;
    assign {expected_last,expected_keep,expected_data}=empty ? incoming : fifo[rd];
    wire [BYTES-1:0] mismatch;
    for (genvar j=0; j<BYTES; j=j+1) begin : lanes
        assign mismatch[j]=expected_keep[j] && out_keep[j] &&
                           expected_data[j*8+:8]!=out_data[j*8+:8];
    end
    wire overflow=push && !pop && pending==COUNT'(DEPTH);
    wire unexpected=pop && empty && !push;
    wire [3:0] event_code=overflow ? 4'd8 : unexpected ? 4'd4 :
        pop ? {2'b0,expected_last!=out_last || expected_keep!=out_keep,|mismatch} : 4'd0;

    function automatic [PTR-1:0] advance(input [PTR-1:0] pos);
        advance=(pos==PTR'(DEPTH-1)) ? '0 : pos+1'b1;
    endfunction
    always @(posedge clk) begin
        if (!reset_n || clear) begin
            pending<=0; rd<=0; wr<=0; matched<=0; error<=0;
        end else if (error==0) begin
            if (event_code!=0) error<=event_code;
            else begin
                if (pop && !(&matched)) matched<=matched+1'b1;
                if (push && !bypass) begin
                    fifo[wr]<=incoming;
                    wr<=advance(wr);
                end
                if (pop && !bypass) rd<=advance(rd);
                if (push && !pop) pending<=pending+1'b1;
                if (pop && !push) pending<=pending-1'b1;
            end
        end
    end
endmodule
