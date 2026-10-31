`timescale 1ns/1ps

module paper_h_mac_approx_tb;

    reg signed [7:0] a0,a1,a2,a3,a4,a5,a6,a7;
    reg signed [7:0] b0,b1,b2,b3,b4,b5,b6,b7;

    reg signed [31:0] acc_in;

    wire signed [31:0] mac_out;

    paper_h_mac_approx dut (
        .a0(a0), .a1(a1), .a2(a2), .a3(a3),
        .a4(a4), .a5(a5), .a6(a6), .a7(a7),

        .b0(b0), .b1(b1), .b2(b2), .b3(b3),
        .b4(b4), .b5(b5), .b6(b6), .b7(b7),

        .acc_in(acc_in),

        .mac_out(mac_out)
    );

    initial begin

        a0=5; a1=5; a2=5; a3=5;
        a4=5; a5=5; a6=5; a7=5;

        b0=-6; b1=-6; b2=-6; b3=-6;
        b4=-6; b5=-6; b6=-6; b7=-6;

        acc_in=0;

        #10;

        $display("Test 1: Approx MAC = %d", mac_out);

        a0=3; a1=3; a2=3; a3=3;
        a4=3; a5=3; a6=3; a7=3;

        b0=4; b1=4; b2=4; b3=4;
        b4=4; b5=4; b6=4; b7=4;

        acc_in=10;

        #10;

        $display("Test 2: Approx MAC = %d", mac_out);

        a0=-5; a1=-5; a2=-5; a3=-5;
        a4=-5; a5=-5; a6=-5; a7=-5;

        b0=-6; b1=-6; b2=-6; b3=-6;
        b4=-6; b5=-6; b6=-6; b7=-6;

        acc_in=20;

        #10;

        $display("Test 3: Approx MAC = %d", mac_out);

        $finish;

    end

endmodule