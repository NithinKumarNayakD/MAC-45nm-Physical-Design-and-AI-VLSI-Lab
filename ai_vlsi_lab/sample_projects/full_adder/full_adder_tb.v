`timescale 1ns/1ps

module full_adder_tb;
    reg  a;
    reg  b;
    reg  cin;
    wire sum;
    wire cout;

    integer errors;
    integer i;
    reg [1:0] expected;

    full_adder dut (
        .a(a),
        .b(b),
        .cin(cin),
        .sum(sum),
        .cout(cout)
    );

    initial begin
        $dumpfile("waveform.vcd");
        $dumpvars(0, full_adder_tb);

        errors = 0;
        $display("=== Full Adder Verification ===");
        $display("a b cin | cout sum | expected | status");
        $display("--------+----------+----------+-------");

        for (i = 0; i < 8; i = i + 1) begin
            {a, b, cin} = i[2:0];
            #10;
            expected = a + b + cin;
            if ({cout, sum} === expected) begin
                $display("%b %b  %b  |  %b    %b  |   %b_%b   | PASS", a, b, cin, cout, sum, expected[1], expected[0]);
            end else begin
                $display("%b %b  %b  |  %b    %b  |   %b_%b   | FAIL", a, b, cin, cout, sum, expected[1], expected[0]);
                errors = errors + 1;
            end
        end

        if (errors == 0) begin
            $display("VERIFICATION: PASS (8/8 test cases passed)");
        end else begin
            $display("VERIFICATION: FAIL (%0d errors detected)", errors);
        end
        $finish;
    end
endmodule
