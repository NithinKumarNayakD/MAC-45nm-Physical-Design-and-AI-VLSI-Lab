`timescale 1ns/1ps

module h_mac_error_tb;

    reg signed [7:0] a0,a1,a2,a3,a4,a5,a6,a7;
    reg signed [7:0] b0,b1,b2,b3,b4,b5,b6,b7;

    reg signed [31:0] acc_in;

    wire signed [31:0] exact_mac;
    wire signed [31:0] approx_mac;

    integer i;

    integer exact_value;
    integer approx_value;
    integer error;

    integer total_cases;
    integer error_cases;
    integer total_abs_error;
    integer max_error;

    real ER;
    real MED;

    // Exact H-MAC
    h_mac exact_unit (
        .a0(a0), .a1(a1), .a2(a2), .a3(a3),
        .a4(a4), .a5(a5), .a6(a6), .a7(a7),

        .b0(b0), .b1(b1), .b2(b2), .b3(b3),
        .b4(b4), .b5(b5), .b6(b6), .b7(b7),

        .acc_in(acc_in),

        .mac_out(exact_mac)
    );

    // Approximate H-MAC
    h_mac_approx approx_unit (
        .a0(a0), .a1(a1), .a2(a2), .a3(a3),
        .a4(a4), .a5(a5), .a6(a6), .a7(a7),

        .b0(b0), .b1(b1), .b2(b2), .b3(b3),
        .b4(b4), .b5(b5), .b6(b6), .b7(b7),

        .acc_in(acc_in),

        .mac_out(approx_mac)
    );

    initial begin

        total_cases = 0;
        error_cases = 0;
        total_abs_error = 0;
        max_error = 0;

        // 100000 random MAC operations

        for (i = 0; i < 100000; i = i + 1) begin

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

            exact_value = exact_mac;
            approx_value = approx_mac;

            error = exact_value - approx_value;

            total_cases = total_cases + 1;

            if (error != 0)
                error_cases = error_cases + 1;

            if (error < 0)
                total_abs_error = total_abs_error - error;
            else
                total_abs_error = total_abs_error + error;

            if ((error < 0 ? -error : error) > max_error)
                max_error = (error < 0 ? -error : error);

        end

        ER = (error_cases * 100.0) / total_cases;

        MED = total_abs_error * 1.0 / total_cases;

        $display("");
        $display("============================================");
        $display("       COMPLETE H-MAC ERROR ANALYSIS");
        $display("============================================");
        $display("Total test cases       = %0d", total_cases);
        $display("Erroneous cases        = %0d", error_cases);
        $display("Error Rate (ER)        = %0.4f %%", ER);
        $display("Mean Error Distance    = %0.4f", MED);
        $display("Maximum Absolute Error = %0d", max_error);
        $display("============================================");

        $finish;

    end

endmodule