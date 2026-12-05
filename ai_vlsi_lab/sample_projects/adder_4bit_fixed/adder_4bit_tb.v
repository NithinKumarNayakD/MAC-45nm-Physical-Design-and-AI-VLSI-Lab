`timescale 1ns/1ps

module adder_4bit_tb;
    reg  [3:0] a;
    reg  [3:0] b;
    wire [4:0] sum;

    integer errors;
    integer expected;

    adder_4bit dut (
        .a(a),
        .b(b),
        .sum(sum)
    );

    task check_add;
        input [3:0] in_a;
        input [3:0] in_b;
        begin
            a = in_a;
            b = in_b;
            #10;
            expected = in_a + in_b;
            if (sum === expected[4:0]) begin
                $display("TEST: %2d + %2d -> expected=%2d actual=%2d (bin=%b) | PASS",
                         a, b, expected, sum, sum);
            end else begin
                $display("TEST: %2d + %2d -> expected=%2d actual=%2d (bin=%b) | FAIL",
                         a, b, expected, sum, sum);
                errors = errors + 1;
            end
        end
    endtask

    initial begin
        $dumpfile("waveform.vcd");
        $dumpvars(0, adder_4bit_tb);

        errors = 0;
        $display("=== Corrected 4-Bit Adder Verification (5-bit output [4:0]) ===");
        check_add(4'd3,  4'd4);
        check_add(4'd7,  4'd8);
        check_add(4'd15, 4'd1);
        check_add(4'd8,  4'd8);
        check_add(4'd15, 4'd15);

        if (errors == 0) begin
            $display("VERIFICATION: PASS (5/5 test cases passed)");
        end else begin
            $display("VERIFICATION: FAIL (%0d/5 test cases failed)", errors);
        end
        $finish;
    end
endmodule
