// Counter source -> two-entry FIFO -> fault injector -> throttled sink.
// start flushes the demo and latches mode. The fault follows 259 samples.
module stream_traffic(
    input wire clk, reset_n, start,
    input wire [1:0] mode,
    output wire tvalid, tready, tlast,
    output wire [31:0] tdata,
    output wire [3:0] tkeep
);
    logic [31:0] fifo [0:1];
    logic rd, wr, running, injected;
    logic [1:0] used, selected;
    logic [31:0] counter;
    logic [8:0] phase;
    wire push = running && used < 2;
    wire inject = running && !injected && phase==259;
    assign tready = running && phase[2:0]!=1 && phase[2:0]!=2;
    assign tvalid = used!=0 && !(inject && selected==1);
    assign tdata = fifo[rd] ^ (inject && selected==3 ? 32'd1 : 32'd0);
    assign tlast = (&fifo[rd][3:0]) ^ (inject && selected==2);
    assign tkeep = 4'hf;
    wire pop = tvalid && tready;
    always @(posedge clk) begin
        if (!reset_n || start) begin
            running<=reset_n && start;
            selected<=mode;
            injected<=0;
            phase<=0;
            used<=0;
            rd<=0;
            wr<=0;
            counter<=0;
        end else if (running) begin
            phase<=phase+1'b1;
            if (inject) injected<=1;
            if (push) begin
                fifo[wr]<=counter;
                counter<=counter+1'b1;
                wr<=!wr;
            end
            if (pop) rd<=!rd;
            if (push!=pop) used<=push ? used+1'b1 : used-1'b1;
        end
    end
endmodule
