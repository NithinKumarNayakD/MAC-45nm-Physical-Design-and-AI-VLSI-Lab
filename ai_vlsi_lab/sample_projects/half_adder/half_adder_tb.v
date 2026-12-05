`timescale 1ns/1ps

module half_adder_tb;
    reg  a;
    reg  b;
    wire sum;
    wire carry;

    integer errors;
    integer i;
    reg expected_sum;
    reg expected_carry;

    half_adder dut (
        .a(a),
        .b(b),
        .sum(sum),
        .carry(carry)
    );

    initial begin
        $dumpfile("waveform.vcd");
        $dumpvars(0, half_adder_tb);

        errors = 0;
        $display("=== Half Adder Verification ===");
        $display("a b | sum carry | expected | status");
        $display("----+-----------+----------+-------");

        for (i = 0; i < 4; i = i + 1) begin
            {a, b} = i[1:0];
            #10;
            expected_sum   = a ^ b;
            expected_carry = a & b;
            if (sum === expected_sum && carry === expected_carry) begin
                $display("%b %b |  %b    %b   |   %b  %b   | PASS", a, b, sum, carry, expected_sum, expected_carry);
            end else begin
                $display("%b %b |  %b    %b   |   %b  %b   | FAIL", a, b, sum, carry, expected_sum, expected_carry);
                errors = errors + 1;
            end
        end

        if (errors == 0) begin
            $display("VERIFICATION: PASS (4/4 test cases passed)");
        end else begin
            $display("VERIFICATION: FAIL (%0d errors detected)", errors);
        end
        $finish;
    end
endmodule
