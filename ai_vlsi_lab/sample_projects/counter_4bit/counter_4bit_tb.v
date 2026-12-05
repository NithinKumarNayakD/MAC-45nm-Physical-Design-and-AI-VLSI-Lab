`timescale 1ns/1ps

module counter_4bit_tb;
    reg        clk;
    reg        rst;
    reg        en;
    wire [3:0] count;

    integer errors;
    integer cycle;

    counter_4bit dut (
        .clk(clk),
        .rst(rst),
        .en(en),
        .count(count)
    );

    initial clk = 1'b0;
    always #5 clk = ~clk;

    initial begin
        $dumpfile("waveform.vcd");
        $dumpvars(0, counter_4bit_tb);

        errors = 0;
        rst = 1'b1;
        en  = 1'b0;
        @(posedge clk);
        #1;
        if (count !== 4'd0) begin
            $display("Reset check FAIL: expected=0 actual=%0d", count);
            errors = errors + 1;
        end else begin
            $display("Reset check PASS: count=%0d", count);
        end

        rst = 1'b0;
        en  = 1'b1;

        for (cycle = 1; cycle <= 16; cycle = cycle + 1) begin
            @(posedge clk);
            #1;
            if (count !== (cycle % 16)) begin
                $display("Cycle %0d FAIL: expected=%0d actual=%0d", cycle, cycle % 16, count);
                errors = errors + 1;
            end else begin
                $display("Cycle %0d PASS: count=%0d", cycle, count);
            end
        end

        // Check enable hold
        en = 1'b0;
        @(posedge clk);
        #1;
        if (count !== 4'd0) begin
            $display("Enable hold FAIL: expected=0 actual=%0d", count);
            errors = errors + 1;
        end else begin
            $display("Enable hold PASS: count=%0d", count);
        end

        if (errors == 0) begin
            $display("VERIFICATION: PASS (All counter checks passed)");
        end else begin
            $display("VERIFICATION: FAIL (%0d errors detected)", errors);
        end
        $finish;
    end
endmodule
