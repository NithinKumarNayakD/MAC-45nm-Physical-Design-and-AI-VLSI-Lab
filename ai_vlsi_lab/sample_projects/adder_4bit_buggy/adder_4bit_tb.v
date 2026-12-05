`timescale 1ns/1ps

module adder_4bit_tb;
    reg  [3:0] a;
    reg  [3:0] b;
    wire [3:0] sum;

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
                $display("TEST: %2d + %2d (bin: %b + %b) -> expected=%2d actual=%2d (bin: exp=%5b act=%b) | PASS",
                         a, b, a, b, expected, sum, expected[4:0], sum);
            end else begin
                $display("TEST: %2d + %2d (bin: %b + %b) -> expected=%2d actual=%2d (bin: exp=%5b act=%b) | FAIL (Carry bit truncated!)",
                         a, b, a, b, expected, sum, expected[4:0], sum);
                errors = errors + 1;
            end
        end
    endtask

    initial begin
        $dumpfile("waveform.vcd");
        $dumpvars(0, adder_4bit_tb);

        errors = 0;
        $display("=== 4-Bit Adder Verification (Testing 4-bit output) ===");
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
