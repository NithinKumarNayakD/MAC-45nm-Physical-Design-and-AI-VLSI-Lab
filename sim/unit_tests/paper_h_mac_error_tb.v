`timescale 1ns/1ps

module paper_h_mac_error_tb;

    reg signed [7:0] a0,a1,a2,a3,a4,a5,a6,a7;
    reg signed [7:0] b0,b1,b2,b3,b4,b5,b6,b7;
    reg signed [31:0] acc_in;

    wire signed [31:0] approx_mac;
    reg signed [31:0] exact_mac;

    integer i;
    integer error_count;
    integer total_cases;
    integer error;
    integer abs_error;
    integer total_error;
    integer max_error;

    paper_h_mac_approx dut (
        .a0(a0), .a1(a1), .a2(a2), .a3(a3),
        .a4(a4), .a5(a5), .a6(a6), .a7(a7),
        .b0(b0), .b1(b1), .b2(b2), .b3(b3),
        .b4(b4), .b5(b5), .b6(b6), .b7(b7),
        .acc_in(acc_in),
        .mac_out(approx_mac)
    );

    initial begin

        error_count = 0;
        total_cases = 0;
        total_error = 0;
        max_error = 0;

        for (i = 0; i < 1000; i = i + 1) begin

            a0 = $random;
            a1 = $random;
            a2 = $random;
            a3 = $random;
            a4 = $random;
            a5 = $random;
            a6 = $random;
            a7 = $random;

            b0 = $random;
            b1 = $random;
            b2 = $random;
            b3 = $random;
            b4 = $random;
            b5 = $random;
            b6 = $random;
            b7 = $random;

            acc_in = $random;

            #1;

            exact_mac =
                acc_in +
                a0*b0 + a1*b1 + a2*b2 + a3*b3 +
                a4*b4 + a5*b5 + a6*b6 + a7*b7;

            error = approx_mac - exact_mac;

            if (error != 0)
                error_count = error_count + 1;

            if (error < 0)
                abs_error = -error;
            else
                abs_error = error;

            total_error = total_error + abs_error;

            if (abs_error > max_error)
                max_error = abs_error;

            total_cases = total_cases + 1;

        end

        $display("");
        $display("========== H-MAC ERROR ANALYSIS ==========");
        $display("Total Cases       = %0d", total_cases);
        $display("Erroneous Cases   = %0d", error_count);
        $display("Error Rate        = %f %%", (error_count * 100.0) / total_cases);
        $display("Mean Error        = %f", total_error * 1.0 / total_cases);
        $display("Maximum Abs Error = %0d", max_error);
        $display("==========================================");

        $finish;

    end

endmodule