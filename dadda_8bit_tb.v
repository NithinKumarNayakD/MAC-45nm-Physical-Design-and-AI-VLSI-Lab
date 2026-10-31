`timescale 1ns/1ps

module dadda_8bit_tb;

    reg [7:0] a;
    reg [7:0] b;

    wire [15:0] product;

    dadda_8bit uut (
        .a(a),
        .b(b),
        .product(product)
    );

    initial begin

        $monitor("A=%d B=%d | Product=%d",
                 a,b,product);

        a=8'd3;
        b=8'd4;
        #10;

        a=8'd15;
        b=8'd15;
        #10;

        a=8'd25;
        b=8'd10;
        #10;

        a=8'd127;
        b=8'd2;
        #10;

        a=8'd255;
        b=8'd255;
        #10;

        $finish;

    end

endmodule