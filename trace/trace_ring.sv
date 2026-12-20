// DEPTH=2**AW. POST in [0, DEPTH-1]. Synchronous oldest-first read.
module trace_ring #(
    parameter integer AW=8, POST=32
)(
    input wire clk, reset_n, arm, sample_en, trigger,
    input wire [38:0] sample,
    input wire [AW-1:0] index_in,
    output logic [38:0] result,
    output logic frozen,
    output logic [AW:0] count
);
    (* ram_style="block" *) logic [38:0] mem [0:(1<<AW)-1];
    logic [AW-1:0] ptr, remaining;
    logic active;
    wire take=active && sample_en && reset_n && !arm;
    wire [AW-1:0] address=(count[AW] ? ptr : '0)+index_in;
    logic [38:0] q;
    logic readable;
    always @(posedge clk) begin
        if (take) mem[ptr]<=sample;
        q<=mem[address];
        readable<=reset_n && !arm && frozen && {1'b0,index_in}<count;
    end
    assign result=readable ? q : 0;
    always @(posedge clk) begin
        if (!reset_n || arm) begin
            count<=0;
            ptr<=0;
            active<=reset_n && arm;
            remaining<=0;
            frozen<=0;
        end else if (take) begin
            ptr<=ptr+1'b1;
            if (!count[AW]) count<=count+1'b1;
            if (remaining!=0) remaining<=remaining-1'b1;
            else if (trigger) remaining<=AW'(POST);
            if (remaining==1 || (POST==0 && trigger)) begin
                active<=0;
                frozen<=1;
            end
        end
    end
endmodule
